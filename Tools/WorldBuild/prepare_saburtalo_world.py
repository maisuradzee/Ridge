#!/usr/bin/env python3
"""Prepare a georeferenced Saburtalo world package for RIDGE / Unreal Engine 5.8."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import xml.etree.ElementTree as ET
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_DEFAULT = ROOT / "Tools" / "WorldBuild" / "saburtalo_world_manifest.json"
OVERPASS_ENDPOINTS = (
    # Global public instances listed by the OpenStreetMap Overpass service directory.
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.vk.com/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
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
WATERWAY_WIDTHS = {
    "river": 18.0, "canal": 8.0, "stream": 3.0, "ditch": 1.0,
    "drain": 1.0, "derelict_canal": 5.0, "fairway": 12.0,
}
POI_AMENITIES = {
    "university", "school", "college", "hospital", "clinic", "doctors",
    "pharmacy", "police", "fire_station", "bus_station", "place_of_worship",
    "marketplace", "sports_centre", "library", "kindergarten", "community_centre",
    "parking", "bank", "fuel", "restaurant", "cafe", "fast_food",
    "food_court", "bar", "pub", "nightclub", "cinema", "theatre",
    "arts_centre", "music_venue", "atm", "post_office", "post_box",
    "parcel_locker", "bus_station", "taxi", "bicycle_rental", "car_rental",
    "car_wash", "charging_station", "toilets", "drinking_water", "fountain",
    "bench", "waste_basket", "recycling", "vending_machine", "veterinary",
    "dentist", "beauty_salon", "hairdresser", "laundry", "internet_cafe",
    "coworking_space", "social_facility", "townhall", "courthouse",
    "registry_office", "childcare", "language_school",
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
    # A node is a point feature, never a road/rail/waterway LineString or an area.
    # The official OSM API bbox fallback returns more tagged nodes than our
    # Overpass selectors, so classify supported tagged nodes before way rules.
    if is_node:
        if tags.get("natural") == "tree":
            return "tree"
        point_keys = (
            "building", "highway", "railway", "waterway", "water", "natural",
            "landuse", "leisure", "amenity", "shop", "public_transport",
            "tourism", "historic", "office", "craft", "entrance",
        )
        return "poi" if any(tags.get(key) for key in point_keys) else None

    # Preserve a building footprint first; public use is retained as an additional POI facet.
    if tags.get("building") and is_closed:
        return "building"
    if (
        tags.get("railway") in {"station", "halt", "tram_stop", "subway_entrance"}
        or tags.get("amenity")
        or tags.get("shop")
        or tags.get("public_transport")
        or tags.get("tourism")
        or tags.get("historic")
        or tags.get("office")
        or tags.get("craft")
        or tags.get("entrance")
        or tags.get("highway") in {"bus_stop", "services", "rest_area"}
    ):
        return "poi"
    if tags.get("highway"):
        return "road"
    if tags.get("waterway") == "riverbank" and is_closed:
        return "water"
    if tags.get("waterway"):
        return "waterway"
    if tags.get("natural") == "water" or tags.get("water") or tags.get("landuse") == "reservoir":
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
        f'way["water"]{box};',
        f'way["landuse"="reservoir"]{box};',
        f'way["natural"~"water|wood|scrub|heath|grassland|wetland"]{box};',
        f'way["landuse"~"forest|grass|meadow|orchard|vineyard|allotments|recreation_ground|village_green|cemetery|conservation"]{box};',
        f'way["leisure"~"park|garden|pitch|playground|nature_reserve"]{box};',
        f'way["amenity"]{box};',
        f'way["tourism"]{box};',
        f'way["historic"]{box};',
        f'way["office"]{box};',
        f'way["craft"]{box};',
        f'way["shop"]{box};',
        f'node["amenity"]{box};',
        f'node["shop"]{box};',
        f'node["public_transport"]{box};',
        f'node["tourism"]{box};',
        f'node["historic"]{box};',
        f'node["office"]{box};',
        f'node["craft"]{box};',
        f'node["entrance"]{box};',
        f'node["highway"="bus_stop"]{box};',
        f'node["railway"="station"]{box};',
        f'node["natural"="tree"]{box};',
    ]
    return "[out:json][timeout:180];\n(\n" + "\n".join(selectors) + "\n);\nout geom;"


def fetch_osm_api_map(bbox: dict[str, float]) -> dict[str, Any]:
    """Fetch the official OSM map API in bounded tiles and reconstruct complete ways.

    A single 5.5 km city bbox can exceed the OSM API's response-size limit.
    Four-by-four requests keep each cell small. The API returns all nodes of
    ways intersecting each cell, so full way geometry can be reconstructed
    after deduplicating the nodes and ways across all cells.
    """
    west, south, east, north = (
        float(bbox["west"]), float(bbox["south"]),
        float(bbox["east"]), float(bbox["north"]),
    )
    if not (west < east and south < north):
        raise ValueError("OSM API bbox must have positive width and height")
    if (east - west) * (north - south) > 0.25:
        raise ValueError("OSM API bbox exceeds the conservative 0.25 square-degree fallback limit")

    columns = 4
    rows = 4
    node_map: dict[int, dict[str, Any]] = {}
    way_map: dict[int, dict[str, Any]] = {}
    source_timestamps: list[str] = []
    endpoints: list[str] = []
    tile_count = 0

    for row in range(rows):
        tile_south = south + (north - south) * row / rows
        tile_north = south + (north - south) * (row + 1) / rows
        for column in range(columns):
            tile_west = west + (east - west) * column / columns
            tile_east = west + (east - west) * (column + 1) / columns
            query = urllib.parse.urlencode({
                "bbox": (
                    f"{tile_west:.7f},{tile_south:.7f},"
                    f"{tile_east:.7f},{tile_north:.7f}"
                )
            })
            endpoint = "https://api.openstreetmap.org/api/0.6/map?" + query
            request = urllib.request.Request(
                endpoint,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/xml",
                },
                method="GET",
            )
            with urllib.request.urlopen(request, timeout=180) as response:
                payload = response.read()
            root = ET.fromstring(payload)
            if root.tag != "osm":
                raise ValueError(f"Official OSM API tile {row},{column} did not return <osm>")
            endpoints.append(endpoint)
            tile_count += 1
            timestamp = root.attrib.get("timestamp")
            if timestamp:
                source_timestamps.append(timestamp)

            for element in root.findall("node"):
                try:
                    node_id = int(element.attrib["id"])
                    latitude = float(element.attrib["lat"])
                    longitude = float(element.attrib["lon"])
                    version = int(element.attrib.get("version", "0"))
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError("OSM API returned a malformed node") from exc
                tags = {
                    tag.attrib["k"]: tag.attrib["v"]
                    for tag in element.findall("tag")
                    if "k" in tag.attrib and "v" in tag.attrib
                }
                previous = node_map.get(node_id)
                if previous is None or version >= int(previous.get("version", 0)):
                    node_map[node_id] = {
                        "type": "node",
                        "id": node_id,
                        "lat": latitude,
                        "lon": longitude,
                        "version": version,
                        "tags": tags,
                    }

            for element in root.findall("way"):
                try:
                    way_id = int(element.attrib["id"])
                    references = [int(node.attrib["ref"]) for node in element.findall("nd")]
                    version = int(element.attrib.get("version", "0"))
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError("OSM API returned a malformed way") from exc
                tags = {
                    tag.attrib["k"]: tag.attrib["v"]
                    for tag in element.findall("tag")
                    if "k" in tag.attrib and "v" in tag.attrib
                }
                previous = way_map.get(way_id)
                if previous is None or version >= int(previous.get("version", 0)):
                    way_map[way_id] = {
                        "id": way_id,
                        "version": version,
                        "refs": references,
                        "tags": tags,
                    }
            # Be polite to the public OSM API: at most one request per second.
            if tile_count < rows * columns:
                time.sleep(1.0)

    elements: list[dict[str, Any]] = [
        {
            "type": "node",
            "id": node["id"],
            "lat": node["lat"],
            "lon": node["lon"],
            "tags": node["tags"],
        }
        for node in node_map.values()
        if node.get("tags")
    ]
    incomplete_ways = 0
    for way in way_map.values():
        references = way["refs"]
        if len(references) < 2 or any(reference not in node_map for reference in references):
            incomplete_ways += 1
            continue
        if not way["tags"]:
            continue
        geometry = [
            {"lat": node_map[reference]["lat"], "lon": node_map[reference]["lon"]}
            for reference in references
        ]
        elements.append({
            "type": "way",
            "id": way["id"],
            "tags": way["tags"],
            "geometry": geometry,
        })

    if not elements:
        raise RuntimeError("Official OSM API returned no tagged nodes or reconstructable ways")

    return {
        "version": 0.6,
        "generator": "OpenStreetMap API",
        "osm3s": {
            "timestamp_osm_base": max(source_timestamps) if source_timestamps else None,
        },
        "fetch_mode": "osm_api_map_tiled",
        "source_api": "https://api.openstreetmap.org/api/0.6/map",
        "osm_api_tile_count": tile_count,
        "osm_api_tile_grid": [columns, rows],
        "osm_api_total_ways": len(way_map),
        "osm_api_incomplete_ways": incomplete_ways,
        "elements": elements,
    }


def fetch_overpass(query: str, bbox: dict[str, float] | None = None) -> dict[str, Any]:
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
            # Overpass serializes full way geometry; allow its declared query timeout.
            with urllib.request.urlopen(request, timeout=210) as response:
                payload = response.read()
            result = json.loads(payload.decode("utf-8"))
            if not isinstance(result.get("elements"), list):
                raise ValueError("Overpass response does not contain an elements array")
            result["fetch_mode"] = "overpass"
            result["source_api"] = endpoint
            return result
        except urllib.error.HTTPError as exc:
            errors.append(f"{endpoint}: HTTP {exc.code}: {exc.reason}")
            if exc.code in {401, 403, 404, 406, 429}:
                # Do not hammer public mirrors or continue repeating a blocked request.
                break
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{endpoint}: {exc}")
        time.sleep(2.0)

    if bbox is not None:
        try:
            fallback = fetch_osm_api_map(bbox)
            fallback["overpass_failures"] = errors
            return fallback
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ET.ParseError, ValueError, RuntimeError) as exc:
            errors.append(f"https://api.openstreetmap.org/api/0.6/map: {exc}")
    raise RuntimeError("All OSM vector sources failed:\n" + "\n".join(errors))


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
            # The Overpass QL timeout is 180 seconds; keep a small client-side
            # margin for serialization and transfer of the full geometry result.
            with urllib.request.urlopen(request, timeout=210) as response:
                payload = response.read()
            result = json.loads(payload.decode("utf-8"))
            if not isinstance(result.get("elements"), list):
                raise ValueError("Overpass response does not contain an elements array")
            return result
        except urllib.error.HTTPError as exc:
            errors.append(f"{endpoint}: HTTP {exc.code}: {exc.reason}")
            # Public instances ask clients to pause after rate-limit responses.
            if exc.code in {406, 429}:
                time.sleep(30.0)
            else:
                time.sleep(3.0)
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{endpoint}: {exc}")
            time.sleep(3.0)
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


def calculate_world_clip_bounds_local_m(
    manifest: dict[str, Any],
    transformer: Any,
    origin_easting: float,
    origin_northing: float,
) -> dict[str, float]:
    """Project the manifest AOI and expand it by the configured world buffer."""
    bbox = manifest["area_of_interest"]
    clip_config = manifest.get("world_clip")
    if not isinstance(clip_config, dict):
        raise ValueError("Manifest world_clip configuration is required")
    buffer_m = clip_config.get("buffer_m")
    if (
        isinstance(buffer_m, bool)
        or not isinstance(buffer_m, (int, float))
        or not math.isfinite(float(buffer_m))
        or float(buffer_m) < 0
        or float(buffer_m) > 5000
    ):
        raise ValueError("world_clip.buffer_m must be finite and between 0 and 5000 metres")
    corners = [
        transformer.transform(float(bbox["west"]), float(bbox["south"])),
        transformer.transform(float(bbox["west"]), float(bbox["north"])),
        transformer.transform(float(bbox["east"]), float(bbox["south"])),
        transformer.transform(float(bbox["east"]), float(bbox["north"])),
    ]
    xs = [float(point[0]) - float(origin_easting) for point in corners]
    ys = [float(point[1]) - float(origin_northing) for point in corners]
    buffer_value = float(buffer_m)
    return {
        "min_x_m": round(min(xs) - buffer_value, 3),
        "min_y_m": round(min(ys) - buffer_value, 3),
        "max_x_m": round(max(xs) + buffer_value, 3),
        "max_y_m": round(max(ys) + buffer_value, 3),
    }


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
            tags.get("amenity")
            or tags.get("shop")
            or tags.get("public_transport")
            or tags.get("tourism")
            or tags.get("historic")
            or tags.get("office")
            or tags.get("craft")
        ):
            props["poi_kind"] = (
                tags.get("amenity") or tags.get("shop") or tags.get("public_transport")
                or tags.get("tourism") or tags.get("historic") or tags.get("office") or tags.get("craft")
                or tags.get("entrance")
            )
            props["poi_name"] = tags.get("name") or tags.get("name:ka") or tags.get("ref")
    elif category == "poi":
        props["poi_kind"] = (
            tags.get("amenity") or tags.get("shop") or tags.get("railway")
            or tags.get("public_transport") or tags.get("tourism") or tags.get("historic")
            or ("entrance" if tags.get("entrance") else None)
            or tags.get("office") or tags.get("craft") or tags.get("highway")
            or "point_of_interest"
        )
        props["poi_name"] = tags.get("name") or tags.get("name:ka") or tags.get("ref")
    elif category == "waterway":
        props["width_m"] = parse_measure(tags.get("width")) or WATERWAY_WIDTHS.get(
            tags.get("waterway", ""), 2.0
        )
        props["waterway_kind"] = tags.get("waterway", "stream")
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


def read_dem_source_metadata(dem_path: Path | None) -> dict[str, Any]:
    """Read source provenance emitted by download_saburtalo_dem.py when available."""
    if dem_path is None:
        return {}
    sidecar = dem_path.with_suffix(".json")
    if not sidecar.is_file():
        return {}
    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    if payload.get("schema") != "ridge.saburtalo.dem-source.v1":
        return {}
    return payload


def assign_building_base_elevations(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Assign DTM bases directly; infer a cautious road-relative base for DSM.

    Copernicus GLO-30 and GLO-90 are DSM products. A building footprint sample
    can describe a roof, not the ground. Nearby road samples are used only as a
    coarse fallback and are explicitly tagged as estimates. A survey-grade DTM
    remains preferred.
    """
    cell_size = 128.0
    road_grid: dict[tuple[int, int], list[tuple[float, float, float]]] = defaultdict(list)
    road_sample_count = 0

    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "road":
            continue
        points = props.get("local_geometry") or []
        elevations = props.get("surface_elevations_m") or []
        if len(points) != len(elevations):
            continue
        for point, elevation in zip(points, elevations):
            if (
                not isinstance(point, list) or len(point) < 2
                or not isinstance(elevation, (int, float))
                or not math.isfinite(float(elevation))
            ):
                continue
            x, y, z = float(point[0]), float(point[1]), float(elevation)
            key = (math.floor(x / cell_size), math.floor(y / cell_size))
            road_grid[key].append((x, y, z))
            road_sample_count += 1

    counts: Counter[str] = Counter()
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "building":
            continue
        kind = props.get("surface_model_kind")
        if kind == "DTM":
            valid = [
                float(value) for value in (props.get("surface_elevations_m") or [])
                if isinstance(value, (int, float)) and math.isfinite(float(value))
            ]
            if valid:
                valid.sort()
                props["base_elevation_m"] = round(valid[len(valid) // 2], 3)
                props["base_elevation_source"] = "declared_dtm_building_footprint_median"
                counts["dtm_direct"] += 1
            continue

        if kind != "DSM":
            continue

        center = props.get("center_local_m")
        if not isinstance(center, list) or len(center) < 2:
            continue
        x, y = float(center[0]), float(center[1])
        cx, cy = math.floor(x / cell_size), math.floor(y / cell_size)
        candidates: list[tuple[float, float]] = []
        seen_cells: set[tuple[int, int]] = set()

        # Expand from the nearest 128 m cell but stop before borrowing an unrelated district's grade.
        for radius in range(0, 5):
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    if max(abs(dx), abs(dy)) != radius:
                        continue
                    key = (cx + dx, cy + dy)
                    if key in seen_cells:
                        continue
                    seen_cells.add(key)
                    for rx, ry, rz in road_grid.get(key, []):
                        distance = math.hypot(rx - x, ry - y)
                        if distance <= 450.0:
                            candidates.append((distance, rz))
            if len(candidates) >= 6:
                break

        candidates.sort(key=lambda item: item[0])
        nearest = candidates[:6]
        if nearest:
            # Use a distance-weighted grade from nearby roads; clamp influence to the local block.
            if nearest[0][0] <= 12.0:
                estimate = nearest[0][1]
            else:
                weights = [1.0 / max(distance, 12.0) ** 2 for distance, _ in nearest]
                estimate = sum(weight * elevation for weight, (_, elevation) in zip(weights, nearest)) / sum(weights)
            props["base_elevation_m"] = round(estimate, 3)
            props["base_elevation_source"] = "nearby_road_surface_idw_estimate"
            props["base_elevation_nearest_road_distance_m"] = round(nearest[0][0], 3)
            counts["dsm_nearby_road_estimate"] += 1
            continue

        surface = props.get("surface_elevation_m")
        height = props.get("height_m")
        if (
            isinstance(surface, (int, float))
            and isinstance(height, (int, float))
            and math.isfinite(float(surface))
            and math.isfinite(float(height))
        ):
            props["base_elevation_m"] = round(float(surface) - float(height), 3)
            props["base_elevation_source"] = "dsm_surface_minus_building_height_low_confidence"
            counts["dsm_height_subtraction_fallback"] += 1
        else:
            props["base_elevation_source"] = "unavailable"
            counts["base_elevation_unavailable"] += 1

    return {
        "road_elevation_sample_count": road_sample_count,
        "building_base_elevation_sources": dict(counts),
    }


def _point_in_ring(point: tuple[float, float], ring: list[list[float]]) -> bool:
    x, y = point
    inside = False
    if len(ring) < 3:
        return False
    previous = ring[-1]
    for current in ring:
        x1, y1 = float(previous[0]), float(previous[1])
        x2, y2 = float(current[0]), float(current[1])
        if ((y1 > y) != (y2 > y)):
            intersection_x = (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1
            if x < intersection_x:
                inside = not inside
        previous = current
    return inside


def _point_segment_distance(
    point: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length_sq = dx * dx + dy * dy
    if length_sq <= 1e-9:
        return math.dist(point, a), 0.0
    t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length_sq))
    projected = (a[0] + dx * t, a[1] + dy * t)
    return math.dist(point, projected), t


def attach_entrance_nodes(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach mapped entrance nodes to nearby building polygons without inventing source IDs."""
    cell_size = 128.0
    building_grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    buildings: list[tuple[dict[str, Any], list[list[float]], tuple[float, float, float, float]]] = []
    entrance_features = []

    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") == "building":
            geometry = props.get("local_geometry") or []
            if not geometry or not isinstance(geometry[0], list):
                continue
            ring = geometry[0]
            points = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
            if len(points) < 3:
                continue
            min_x = min(float(point[0]) for point in points)
            max_x = max(float(point[0]) for point in points)
            min_y = min(float(point[1]) for point in points)
            max_y = max(float(point[1]) for point in points)
            index = len(buildings)
            buildings.append((props, points, (min_x, min_y, max_x, max_y)))
            for cell_x in range(math.floor((min_x - 16.0) / cell_size), math.floor((max_x + 16.0) / cell_size) + 1):
                for cell_y in range(math.floor((min_y - 16.0) / cell_size), math.floor((max_y + 16.0) / cell_size) + 1):
                    building_grid[(cell_x, cell_y)].append(index)
        elif props.get("category") == "poi" and props.get("poi_kind") == "entrance":
            local = props.get("local_geometry")
            if isinstance(local, list) and len(local) >= 2 and isinstance(local[0], (int, float)):
                entrance_features.append((props, (float(local[0]), float(local[1]))))

    attached = 0
    unmatched = 0
    for entrance_props, point in entrance_features:
        cx, cy = math.floor(point[0] / cell_size), math.floor(point[1] / cell_size)
        candidate_indices: set[int] = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                candidate_indices.update(building_grid.get((cx + dx, cy + dy), []))
        best: tuple[float, dict[str, Any]] | None = None
        for index in candidate_indices:
            building_props, ring, bounds = buildings[index]
            min_x, min_y, max_x, max_y = bounds
            if point[0] < min_x - 16.0 or point[0] > max_x + 16.0 or point[1] < min_y - 16.0 or point[1] > max_y + 16.0:
                continue
            is_inside = _point_in_ring(point, ring)
            nearest = float("inf")
            for edge_index, a in enumerate(ring):
                b = ring[(edge_index + 1) % len(ring)]
                distance, _ = _point_segment_distance(
                    point,
                    (float(a[0]), float(a[1])),
                    (float(b[0]), float(b[1])),
                )
                nearest = min(nearest, distance)
            if is_inside or nearest <= 12.0:
                score = 0.0 if is_inside else nearest
                if best is None or score < best[0]:
                    best = (score, building_props)

        if best is None:
            unmatched += 1
            continue
        target = best[1]
        target.setdefault("entrances_local_m", []).append({
            "position_local_m": [round(point[0], 3), round(point[1], 3)],
            "osm_node_id": entrance_props.get("osm_id"),
            "source": "OpenStreetMap_entrance_node",
        })
        attached += 1

    return {
        "mapped_entrance_nodes": len(entrance_features),
        "entrance_nodes_attached_to_buildings": attached,
        "entrance_nodes_unmatched": unmatched,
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


def build_report_warnings(
    has_dem: bool,
    elevation_model: str,
    dem_source_metadata: dict[str, Any],
    fetch_mode: str,
    raw: dict[str, Any],
) -> list[str]:
    """Return only warnings that match the elevation inputs actually used."""
    warnings = [
        "OSM geometry completeness depends on local mapping coverage.",
        "Estimated building heights and road widths are visual proxies, not survey measurements.",
        "The AOI is a gameplay authoring rectangle, not an official administrative boundary.",
        "Terrain, materials, building interiors, navigation and runtime behavior are separate acceptance gates.",
    ]

    if has_dem and elevation_model == "DSM":
        dataset = dem_source_metadata.get("selected_dataset") or "The declared DSM"
        warnings.append(
            f"{dataset} is a Digital Surface Model and includes buildings/vegetation; "
            "do not treat it as bare-earth ground truth."
        )
        warnings.extend([
            "Building bases on DSM are approximated from nearby road surface samples; these are not surveyed foundation elevations.",
            "For final road crowns, building pads, stairs and ramps, supply a survey-grade DTM and pass --elevation-model DTM.",
        ])
    elif has_dem and elevation_model == "DTM":
        warnings.append(
            "The declared DTM must be verified as bare-earth, correctly dated and vertically referenced."
        )
    else:
        warnings.extend([
            "No DEM/DTM source has been applied.",
            "No --dem means elevation samples are not attached; the UE greybox uses a flat zero-height placeholder.",
        ])

    if fetch_mode in {"osm_api_map", "osm_api_map_tiled"}:
        warnings.extend([
            "The OSM API bbox fallback reconstructs way geometry from node references but does not assemble relation-only multipolygon geometry.",
            f"The OSM API fallback skipped {raw.get('osm_api_incomplete_ways', 0)} ways with incomplete node references.",
        ])
    return warnings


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
    try:
        dem_source_metadata = read_dem_source_metadata(args.dem)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Could not read DEM provenance sidecar: {exc}") from exc
    if dem_source_metadata and dem_source_metadata.get("surface_model_kind") != args.elevation_model:
        raise SystemExit(
            "DEM sidecar surface_model_kind does not match --elevation-model; "
            "do not relabel a DSM as a DTM or vice versa."
        )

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

    clip_bounds = calculate_world_clip_bounds_local_m(manifest, transformer, origin_e, origin_n)
    clip_buffer_m = float(manifest["world_clip"]["buffer_m"])

    if raw_path.exists() and not args.refresh:
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        fetch_mode = str(raw.get("fetch_mode") or "cache")
    else:
        query = overpass_query(bbox)
        raw = fetch_overpass(query, bbox)
        raw_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        fetch_mode = str(raw.get("fetch_mode") or "overpass")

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

    building_base_summary = assign_building_base_elevations(features)
    entrance_summary = attach_entrance_nodes(features)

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
            "source_api": raw.get("source_api"),
            "osm_api_incomplete_ways": raw.get("osm_api_incomplete_ways", 0),
            "osm_api_tile_count": raw.get("osm_api_tile_count"),
            "osm_api_tile_grid": raw.get("osm_api_tile_grid"),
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
            "world_clip_bounds_local_m": clip_bounds,
            "world_clip_buffer_m": clip_buffer_m,
            "attribution": "© OpenStreetMap contributors",
            "license": "ODbL-1.0",
            "license_url": "https://www.openstreetmap.org/copyright",
            "height_estimates_are_not_survey_data": True,
            "surface_elevation_source": str(args.dem) if args.dem else "not_sampled",
            "surface_model_kind": args.elevation_model if args.dem else "not_available",
            "elevation_source": dem_source_metadata.get("selected_dataset") or dem_source_metadata.get("source"),
            "elevation_source_resolution_m": dem_source_metadata.get("source_resolution_m"),
            "elevation_source_sha256": dem_source_metadata.get("sha256"),
            "elevation_vertical_datum": dem_source_metadata.get("vertical_datum"),
            "elevation_adapted_data_notice": dem_source_metadata.get("adapted_data_notice"),
            "elevation_required_disclaimer": dem_source_metadata.get("required_disclaimer"),
            "building_base_elevation_policy": "DTM_direct_or_nearby_road_surface_estimate_for_DSM",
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
        "elevation_source": dem_source_metadata.get("selected_dataset") or dem_source_metadata.get("source"),
        "elevation_resolution_m": dem_source_metadata.get("source_resolution_m"),
        "elevation_vertical_datum": dem_source_metadata.get("vertical_datum"),
        "elevation_source_sha256": dem_source_metadata.get("sha256"),
        **building_base_summary,
        **entrance_summary,
        "world_clip_bounds_local_m": clip_bounds,
        "world_clip_buffer_m": clip_buffer_m,
        "source_crs": coords["source_crs"],
        "projected_crs": coords["projected_crs"],
        "world_origin": package["metadata"]["world_origin"],
        "output_path": str(output_path.relative_to(ROOT)) if output_path.is_relative_to(ROOT) else str(output_path),
        "warnings": build_report_warnings(
            bool(args.dem), args.elevation_model, dem_source_metadata, fetch_mode, raw
        ),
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
