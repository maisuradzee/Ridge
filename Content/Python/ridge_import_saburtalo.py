# RIDGE Saburtalo World Partition importer — UE 5.8 editor-only.
# Builds chunked, real polygon meshes. Run through Tools -> Execute Python Script.

import json
import math
import os
import sys
from collections import Counter
from datetime import datetime, timezone

import unreal

PROJECT_ROOT = unreal.Paths.project_dir()
WORLD_PACKAGE = os.path.join(
    PROJECT_ROOT, "RIDGE_GIS", "Data", "WorldBuild", "generated", "saburtalo_world.geojson"
)
REPORT_PATH = os.path.join(
    PROJECT_ROOT, "RIDGE_GIS", "Data", "QA", "ridge_saburtalo_worldbuild_report.json"
)
MANIFEST_PATH = os.path.join(
    PROJECT_ROOT, "Tools", "WorldBuild", "saburtalo_world_manifest.json"
)
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "Tools", "WorldBuild"))
from validate_world_package import validate_world_package
from mesh_geometry import (
    clean_ring,
    extruded_building_mesh,
    merge_mesh,
    oriented_rectangle_fits,
    polygon_anchor,
    polygon_surface_mesh,
    staircase_mesh,
    road_strip_mesh,
    signed_area,
    tile_key,
    clip_triangle_mesh_to_bounds,
    split_triangle_mesh_by_tiles,
    split_mesh_into_batches,
)

MAP_PATH = "/Game/Maps/Saburtalo_Blockout/SB_Blockout_01"
RUN_TAG = "RIDGE_WORLD_BUILD_SABURTALO"
ENV_TAG = "RIDGE_WORLD_ENV_SABURTALO"
TILE_SIZE_M = 256.0
MAX_BUILDINGS = 12000
MAX_BUILDING_FLOORS = 50000
MAX_VERTICES_PER_MESH_ACTOR = 120000
MAX_TRIANGLES_PER_MESH_ACTOR = 100000
HLOD_LAYER_FOLDER = "/Game/WorldPartition/HLODLayers"
HLOD_LAYER_NAME = "HLOD_Saburtalo_Simplified"
HLOD_LAYER_ASSET_PATH = HLOD_LAYER_FOLDER + "/" + HLOD_LAYER_NAME
HLOD_CELL_SIZE_CM = 51200
HLOD_LOADING_RANGE_CM = 76800.0
HLOD_SOURCE_SURFACES = {
    "building_shell",
    "roads",
    "bridges",
    "bridge_piers",
    "sidewalks",
    "rail",
    "green",
    "trees",
    "water",
}
MAX_STAIR_FLIGHTS = 30000
MAX_ROAD_SEGMENTS = 50000
MAX_POI = 10000
MAX_TREES = 10000
MAX_FACADE_WINDOWS = 90000
MAX_BALCONIES = 16000
MAX_STREETLIGHTS = 4000
ROAD_CLASSES_WITH_SIDEWALKS = {
    "primary", "secondary", "tertiary", "residential",
    "unclassified", "service", "living_street",
}
MAJOR_ROAD_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary"}

MATERIAL_SPECS = {
    "building_shell": ("M_Ridge_Concrete", (0.46, 0.43, 0.38), 0.86),
    "building_floors": ("M_Ridge_InteriorFloor", (0.38, 0.36, 0.32), 0.92),
    "building_stairs": ("M_Ridge_InteriorStairs", (0.34, 0.33, 0.30), 0.90),
    "building_entry": ("M_Ridge_Entrance", (0.27, 0.23, 0.19), 0.74),
    "building_windows": ("M_Ridge_Glass", (0.035, 0.085, 0.115), 0.20),
    "balconies": ("M_Ridge_Balcony", (0.58, 0.55, 0.49), 0.78),
    "roads": ("M_Ridge_Asphalt", (0.065, 0.075, 0.082), 0.94),
    "bridges": ("M_Ridge_BridgeDeck", (0.22, 0.23, 0.23), 0.88),
    "bridge_piers": ("M_Ridge_BridgeConcrete", (0.42, 0.41, 0.37), 0.91),
    "sidewalks": ("M_Ridge_Sidewalk", (0.31, 0.30, 0.28), 0.90),
    "road_markings": ("M_Ridge_RoadMarking", (0.78, 0.75, 0.66), 0.82),
    "rail": ("M_Ridge_Rail", (0.105, 0.115, 0.12), 0.38),
    "green": ("M_Ridge_GroundGreen", (0.105, 0.17, 0.085), 0.96),
    "water": ("M_Ridge_Water", (0.035, 0.115, 0.16), 0.22),
    "trees": ("M_Ridge_Foliage", (0.075, 0.16, 0.065), 0.96),
    "streetlights": ("M_Ridge_StreetFurniture", (0.16, 0.17, 0.17), 0.48),
    "bridge_railings": ("M_Ridge_BridgeMetal", (0.25, 0.27, 0.28), 0.42),
    "bus_shelter": ("M_Ridge_BusShelter", (0.28, 0.32, 0.33), 0.38),
    "bus_shelter_glass": ("M_Ridge_BusShelterGlass", (0.12, 0.25, 0.30), 0.17),
    "bus_bench": ("M_Ridge_BusBench", (0.28, 0.24, 0.18), 0.78),
    "poi": ("M_Ridge_POI", (0.75, 0.35, 0.08), 0.55),
}


def read_json(path):
    if not os.path.isfile(path):
        raise RuntimeError("Required file is missing: " + path)
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def ensure_target_map():
    editor = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    object_path = MAP_PATH + ".SB_Blockout_01"
    if unreal.EditorAssetLibrary.does_asset_exist(object_path):
        if not editor.load_level(MAP_PATH):
            raise RuntimeError("Could not load existing map " + MAP_PATH)
        return "loaded_existing"
    if not unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
        raise RuntimeError("Could not save dirty editor packages; map switch cancelled.")
    if not editor.new_level(MAP_PATH, True):
        raise RuntimeError("Could not create World Partition map " + MAP_PATH)
    return "created_world_partition"


def actor_tags(actor):
    try:
        return [str(tag) for tag in actor.get_editor_property("tags")]
    except Exception:
        return []


def clear_previous_import(actor_api, keep_build_id):
    """Remove prior generations only after the new generation has been staged successfully."""
    keep_tag = "RIDGE_BUILD_ID:" + str(keep_build_id)
    removed = 0
    for actor in actor_api.get_all_level_actors():
        tags = actor_tags(actor)
        if RUN_TAG in tags and keep_tag not in tags:
            if actor_api.destroy_actor(actor):
                removed += 1
    return removed


def feature_polygon(props):
    local = props.get("local_geometry")
    if not isinstance(local, list) or not local:
        return None
    if isinstance(local[0], list) and local[0] and isinstance(local[0][0], (int, float)):
        return local[0]
    return None


def feature_line(props):
    local = props.get("local_geometry")
    if not isinstance(local, list) or len(local) < 2:
        return []
    if isinstance(local[0], list) and len(local[0]) >= 2 and isinstance(local[0][0], (int, float)):
        return local
    return []


def surface_z(props, index=None):
    samples = props.get("surface_elevations_m") or []
    if index is not None and 0 <= index < len(samples):
        value = samples[index]
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            return float(value)
    value = props.get("surface_elevation_m")
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    valid = [float(v) for v in samples if isinstance(v, (int, float)) and math.isfinite(float(v))]
    if valid:
        valid.sort()
        return valid[len(valid) // 2]
    return 0.0


def feature_name(props, fallback):
    tags = props.get("tags") or {}
    name = tags.get("name") or tags.get("name:ka") or tags.get("ref") or fallback
    return str(name).replace("/", "-").replace("\\", "-")[:72]


def new_bucket(buckets, kind, x_m, y_m):
    tx, ty = tile_key(float(x_m), float(y_m), TILE_SIZE_M)
    key = (tx, ty, kind)
    if key not in buckets:
        buckets[key] = {
            "vertices": [],
            "triangles": [],
            "origin": (tx * TILE_SIZE_M, ty * TILE_SIZE_M),
        }
    return buckets[key]


def add_mesh(buckets, kind, x_m, y_m, vertices, triangles, tile_origin=None):
    if not vertices or not triangles:
        return
    if tile_origin is None:
        bucket = new_bucket(buckets, kind, x_m, y_m)
    else:
        tx = int(round(float(tile_origin[0]) / TILE_SIZE_M))
        ty = int(round(float(tile_origin[1]) / TILE_SIZE_M))
        key = (tx, ty, kind)
        if key not in buckets:
            buckets[key] = {
                "vertices": [],
                "triangles": [],
                "origin": (float(tile_origin[0]), float(tile_origin[1])),
            }
        bucket = buckets[key]
    merge_mesh(bucket["vertices"], bucket["triangles"], vertices, triangles)


def add_horizontal_rect(buckets, kind, x_m, y_m, z_m, width_m, length_m, yaw_degrees=0.0):
    tile = (
        math.floor(x_m / TILE_SIZE_M) * TILE_SIZE_M,
        math.floor(y_m / TILE_SIZE_M) * TILE_SIZE_M,
    )
    angle = math.radians(yaw_degrees)
    cs, sn = math.cos(angle), math.sin(angle)
    corners = [
        (-length_m * 0.5, -width_m * 0.5),
        (length_m * 0.5, -width_m * 0.5),
        (length_m * 0.5, width_m * 0.5),
        (-length_m * 0.5, width_m * 0.5),
    ]
    vertices = []
    for lx, ly in corners:
        x = x_m + lx * cs - ly * sn
        y = y_m + lx * sn + ly * cs
        vertices.append(((x - tile[0]) * 100.0, (y - tile[1]) * 100.0, z_m * 100.0))
    add_mesh(buckets, kind, x_m, y_m, vertices, [0, 1, 2, 0, 2, 3])


def add_ellipsoid(buckets, kind, x_m, y_m, z_m, radius_x_m, radius_y_m, radius_z_m):
    tile = (
        math.floor(x_m / TILE_SIZE_M) * TILE_SIZE_M,
        math.floor(y_m / TILE_SIZE_M) * TILE_SIZE_M,
    )
    rings, segments = 5, 10
    vertices = []
    for ring_index in range(1, rings):
        phi = math.pi * ring_index / rings
        for segment in range(segments):
            theta = 2.0 * math.pi * segment / segments
            x = x_m + radius_x_m * math.sin(phi) * math.cos(theta)
            y = y_m + radius_y_m * math.sin(phi) * math.sin(theta)
            z = z_m + radius_z_m * math.cos(phi)
            vertices.append(((x - tile[0]) * 100.0, (y - tile[1]) * 100.0, z * 100.0))
    top_index = len(vertices)
    vertices.append(((x_m - tile[0]) * 100.0, (y_m - tile[1]) * 100.0, (z_m + radius_z_m) * 100.0))
    bottom_index = len(vertices)
    vertices.append(((x_m - tile[0]) * 100.0, (y_m - tile[1]) * 100.0, (z_m - radius_z_m) * 100.0))
    triangles = []
    for segment in range(segments):
        nxt = (segment + 1) % segments
        triangles.extend((top_index, segment, nxt))
        last_ring = (rings - 2) * segments
        triangles.extend((bottom_index, last_ring + nxt, last_ring + segment))
    for ring_index in range(rings - 2):
        first = ring_index * segments
        second = (ring_index + 1) * segments
        for segment in range(segments):
            nxt = (segment + 1) % segments
            a, b, d, e = first + segment, first + nxt, second + nxt, second + segment
            # Ring traversal moves downward in latitude; reverse the face winding for outward normals.
            triangles.extend((a, d, b, a, e, d))
    add_mesh(buckets, kind, x_m, y_m, vertices, triangles)


def add_bus_shelter(buckets, x_m, y_m, z_m, yaw_degrees=0.0):
    angle = math.radians(yaw_degrees)
    cs, sn = math.cos(angle), math.sin(angle)
    def offset(local_x, local_y):
        return x_m + local_x * cs - local_y * sn, y_m + local_x * sn + local_y * cs

    # Four slim posts, a canopy, a rear wind screen and a compact bench.
    for lx in (-1.45, 1.45):
        for ly in (-0.72, 0.72):
            px, py = offset(lx, ly)
            add_vertical_cylinder(buckets, "bus_shelter", px, py, z_m, 0.055, 2.45, sides=8)
    add_horizontal_rect(buckets, "bus_shelter", x_m, y_m, z_m + 2.48, 1.65, 3.25, yaw_degrees)
    bx, by = offset(0.0, 0.68)
    add_horizontal_rect(buckets, "bus_bench", bx, by, z_m + 0.48, 0.38, 1.75, yaw_degrees)
    for lx in (-0.68, 0.68):
        px, py = offset(lx, 0.68)
        add_vertical_cylinder(buckets, "bus_shelter", px, py, z_m, 0.035, 0.46, sides=6)
    # Back panel, glazed but kept as a visual-only, non-colliding surface.
    left, right = offset(-1.38, 0.70), offset(1.38, 0.70)
    origin = (
        math.floor(x_m / TILE_SIZE_M) * TILE_SIZE_M,
        math.floor(y_m / TILE_SIZE_M) * TILE_SIZE_M,
    )
    add_vertical_barrier(
        buckets, "bus_shelter_glass", left, right,
        z_m + 0.45, z_m + 0.45, 0.0, 1.65, origin
    )


def add_vertical_cylinder(buckets, kind, x_m, y_m, z_m, radius_m, height_m, sides=8):
    tile = (math.floor(x_m / TILE_SIZE_M) * TILE_SIZE_M, math.floor(y_m / TILE_SIZE_M) * TILE_SIZE_M)
    vertices = []
    triangles = []
    for ring_z in (z_m, z_m + height_m):
        for i in range(sides):
            angle = 2.0 * math.pi * i / sides
            vertices.append((
                (x_m - tile[0] + math.cos(angle) * radius_m) * 100.0,
                (y_m - tile[1] + math.sin(angle) * radius_m) * 100.0,
                ring_z * 100.0,
            ))
    for i in range(sides):
        nxt = (i + 1) % sides
        triangles.extend((i, nxt, sides + nxt, i, sides + nxt, sides + i))
    add_mesh(buckets, kind, x_m, y_m, vertices, triangles)


def add_vertical_barrier(buckets, kind, a, b, z1_m, z2_m, offset_m, height_m, tile_origin):
    dx, dy = float(b[0]) - float(a[0]), float(b[1]) - float(a[1])
    length = math.hypot(dx, dy)
    if length < 0.5:
        return
    nx, ny = -dy / length, dx / length
    ax = float(a[0]) + nx * offset_m
    ay = float(a[1]) + ny * offset_m
    bx = float(b[0]) + nx * offset_m
    by = float(b[1]) + ny * offset_m
    vertices = [
        ((ax - tile_origin[0]) * 100.0, (ay - tile_origin[1]) * 100.0, z1_m * 100.0),
        ((bx - tile_origin[0]) * 100.0, (by - tile_origin[1]) * 100.0, z2_m * 100.0),
        ((bx - tile_origin[0]) * 100.0, (by - tile_origin[1]) * 100.0, (z2_m + height_m) * 100.0),
        ((ax - tile_origin[0]) * 100.0, (ay - tile_origin[1]) * 100.0, (z1_m + height_m) * 100.0),
    ]
    # Double-sided thin wall, with no collision so railing detail does not inflate physics cost.
    triangles = [0, 1, 2, 0, 2, 3, 0, 2, 1, 0, 3, 2]
    add_mesh(buckets, kind, (float(a[0]) + float(b[0])) * 0.5,
             (float(a[1]) + float(b[1])) * 0.5, vertices, triangles, tile_origin=tile_origin)


def add_cone(buckets, kind, x_m, y_m, z_m, radius_m, height_m, sides=8):
    tile = (math.floor(x_m / TILE_SIZE_M) * TILE_SIZE_M, math.floor(y_m / TILE_SIZE_M) * TILE_SIZE_M)
    vertices = []
    for i in range(sides):
        angle = 2.0 * math.pi * i / sides
        vertices.append((
            (x_m - tile[0] + math.cos(angle) * radius_m) * 100.0,
            (y_m - tile[1] + math.sin(angle) * radius_m) * 100.0,
            z_m * 100.0,
        ))
    vertices.append(((x_m - tile[0]) * 100.0, (y_m - tile[1]) * 100.0, (z_m + height_m) * 100.0))
    triangles = []
    tip = sides
    for i in range(sides):
        triangles.extend((i, (i + 1) % sides, tip))
    add_mesh(buckets, kind, x_m, y_m, vertices, triangles)


def add_facade_details(buckets, props, polygon, tile_origin, height_m, counters):
    tags = props.get("tags") or {}
    building_kind = (tags.get("building") or "").lower()
    levels_value = props.get("levels")
    try:
        floors = int(round(float(levels_value))) if levels_value is not None else int(round(height_m / 3.1))
    except (TypeError, ValueError):
        floors = int(round(height_m / 3.1))
    floors = max(1, min(floors, 32))
    floor_height = height_m / floors
    elevations = props.get("surface_elevations_m") or []
    if len(elevations) == len(polygon) + 1:
        elevations = elevations[:-1]
    if len(elevations) != len(polygon):
        fallback = surface_z(props)
        elevations = [fallback] * len(polygon)

    building_is_residential = building_kind in {
        "apartments", "residential", "house", "dormitory", "terrace"
    }

    # OSM rings may arrive clockwise or counter-clockwise; always offset details outwards.
    orientation = 1.0 if signed_area([(float(p[0]), float(p[1])) for p in polygon]) >= 0 else -1.0
    # Correct face winding so exterior detail remains visible for either source ring orientation.
    face_triangles = [0, 1, 2, 0, 2, 3] if orientation > 0 else [0, 3, 2, 0, 2, 1]
    # Windows are placed on every sufficiently long exterior edge and are merged per 256 m tile.
    for edge_i in range(len(polygon)):
        a = polygon[edge_i]
        b = polygon[(edge_i + 1) % len(polygon)]
        dx, dy = float(b[0]) - float(a[0]), float(b[1]) - float(a[1])
        length = math.hypot(dx, dy)
        if length < 5.0:
            continue
        nx, ny = orientation * dy / length, -orientation * dx / length
        window_count = max(1, min(12, int(length / 3.2)))
        window_width = min(1.35, (length / window_count) * 0.55)
        z_base = (float(elevations[edge_i]) + float(elevations[(edge_i + 1) % len(polygon)])) * 0.5
        for floor in range(floors):
            if floor_height < 2.2:
                continue
            sill = 0.85 if floor == 0 else 0.72
            window_h = min(1.55, max(0.9, floor_height * 0.52))
            center_z = z_base + floor * floor_height + sill + window_h * 0.5
            for j in range(window_count):
                if counters["facade_windows"] >= MAX_FACADE_WINDOWS:
                    return
                along = (j + 0.5) / window_count
                cx = float(a[0]) + dx * along + nx * 0.035
                cy = float(a[1]) + dy * along + ny * 0.035
                half = window_width * 0.5
                half_h = window_h * 0.5
                local = [
                    ((cx - dx / length * half - tile_origin[0]) * 100.0,
                     (cy - dy / length * half - tile_origin[1]) * 100.0,
                     (center_z - half_h) * 100.0),
                    ((cx + dx / length * half - tile_origin[0]) * 100.0,
                     (cy + dy / length * half - tile_origin[1]) * 100.0,
                     (center_z - half_h) * 100.0),
                    ((cx + dx / length * half - tile_origin[0]) * 100.0,
                     (cy + dy / length * half - tile_origin[1]) * 100.0,
                     (center_z + half_h) * 100.0),
                    ((cx - dx / length * half - tile_origin[0]) * 100.0,
                     (cy - dy / length * half - tile_origin[1]) * 100.0,
                     (center_z + half_h) * 100.0),
                ]
                add_mesh(buckets, "building_windows", cx, cy, local, face_triangles, tile_origin=tile_origin)
                counters["facade_windows"] += 1

                if building_is_residential and (j % 3 == 1) and counters["balconies"] < MAX_BALCONIES:
                    balcony_depth = 0.72
                    bx, by = cx + nx * 0.35, cy + ny * 0.35
                    base_z = z_base + floor * floor_height + 0.72
                    slab = [
                        ((bx - dx / length * half - nx * balcony_depth * 0.5 - tile_origin[0]) * 100.0,
                         (by - dy / length * half - ny * balcony_depth * 0.5 - tile_origin[1]) * 100.0,
                         base_z * 100.0),
                        ((bx + dx / length * half - nx * balcony_depth * 0.5 - tile_origin[0]) * 100.0,
                         (by + dy / length * half - ny * balcony_depth * 0.5 - tile_origin[1]) * 100.0,
                         base_z * 100.0),
                        ((bx + dx / length * half + nx * balcony_depth * 0.5 - tile_origin[0]) * 100.0,
                         (by + dy / length * half + ny * balcony_depth * 0.5 - tile_origin[1]) * 100.0,
                         base_z * 100.0),
                        ((bx - dx / length * half + nx * balcony_depth * 0.5 - tile_origin[0]) * 100.0,
                         (by - dy / length * half + ny * balcony_depth * 0.5 - tile_origin[1]) * 100.0,
                         base_z * 100.0),
                    ]
                    add_mesh(buckets, "balconies", bx, by, slab, face_triangles, tile_origin=tile_origin)
                    counters["balconies"] += 1


def building_axis(polygon, center):
    points = [(float(point[0]), float(point[1])) for point in polygon]
    cx, cy = float(center[0]), float(center[1])
    cxx = sum((p[0] - cx) ** 2 for p in points) / max(1, len(points))
    cyy = sum((p[1] - cy) ** 2 for p in points) / max(1, len(points))
    cxy = sum((p[0] - cx) * (p[1] - cy) for p in points) / max(1, len(points))
    angle = 0.5 * math.atan2(2.0 * cxy, cxx - cyy)
    ux, uy = math.cos(angle), math.sin(angle)
    vx, vy = -uy, ux
    pu = [p[0] * ux + p[1] * uy for p in points]
    pv = [p[0] * vx + p[1] * vy for p in points]
    span_u, span_v = max(pu) - min(pu), max(pv) - min(pv)
    if span_v > span_u:
        return angle + math.pi * 0.5, span_v, span_u
    return angle, span_u, span_v


def select_building_doorways(polygon, props):
    ring = clean_ring(polygon)
    if signed_area(ring) < 0:
        ring.reverse()
    mapped = props.get("entrances_local_m") or []
    doorways = []
    positions = []
    for entrance in mapped:
        point = entrance.get("position_local_m") if isinstance(entrance, dict) else None
        if not isinstance(point, list) or len(point) < 2:
            continue
        px, py = float(point[0]), float(point[1])
        best = None
        for edge_index, a in enumerate(ring):
            b = ring[(edge_index + 1) % len(ring)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            length_sq = dx * dx + dy * dy
            if length_sq <= 0.1:
                continue
            t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / length_sq))
            qx, qy = a[0] + dx * t, a[1] + dy * t
            distance = math.hypot(px - qx, py - qy)
            if best is None or distance < best[0]:
                best = (distance, edge_index, t, (qx, qy))
        if best and best[0] <= 12.0:
            _, edge_index, t, snapped = best
            edge_length = math.dist(ring[edge_index], ring[(edge_index + 1) % len(ring)])
            width = min(1.25, max(0.9, edge_length * 0.28))
            if any(item[0] == edge_index and abs(item[1] - t) * edge_length < 1.6 for item in doorways):
                continue
            doorways.append((edge_index, t, width, 2.15))
            positions.append({
                "edge_index": edge_index,
                "center_t": t,
                "position_local_m": [round(snapped[0], 3), round(snapped[1], 3)],
                "source": "osm_mapped_entrance",
            })
    if doorways:
        return ring, doorways, positions, "osm_mapped"
    # Where source data has no entrance, cut one conservative proxy doorway on the longest façade.
    longest = max(
        range(len(ring)),
        key=lambda index: math.dist(ring[index], ring[(index + 1) % len(ring)]),
    )
    edge_length = math.dist(ring[longest], ring[(longest + 1) % len(ring)])
    if edge_length < 1.5:
        return ring, [], [], "unavailable"
    doorways.append((longest, 0.5, min(1.1, edge_length * 0.55), 2.15))
    a, b = ring[longest], ring[(longest + 1) % len(ring)]
    position = [(a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5]
    positions.append({
        "edge_index": longest,
        "center_t": 0.5,
        "position_local_m": [round(position[0], 3), round(position[1], 3)],
        "source": "generated_entrance_proxy",
    })
    return ring, doorways, positions, "generated_proxy"


def add_building_entry_canopies(buckets, ring, door_positions, base_z, counters):
    for door in door_positions:
        edge_index = int(door["edge_index"])
        a = ring[edge_index]
        b = ring[(edge_index + 1) % len(ring)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length < 0.5:
            continue
        t = float(door["center_t"])
        cx = float(a[0]) + dx * t
        cy = float(a[1]) + dy * t
        nx, ny = dy / length, -dx / length
        canopy_x = cx + nx * 0.55
        canopy_y = cy + ny * 0.55
        yaw = math.degrees(math.atan2(dy, dx))
        add_horizontal_rect(buckets, "building_entry", canopy_x, canopy_y,
                            base_z + 2.28, 1.0, 1.65, yaw)
        for side in (-0.62, 0.62):
            px = cx + (dx / length) * side + nx * 0.75
            py = cy + (dy / length) * side + ny * 0.75
            add_vertical_cylinder(buckets, "building_entry", px, py, base_z, 0.045, 2.25, sides=6)
        counters["building_entry_canopies"] += 1


def add_building_interiors(buckets, polygon, center, origin, base_z, height, floors, counters):
    floor_height = height / max(1, floors)
    ring = clean_ring(polygon)
    if signed_area(ring) < 0:
        ring.reverse()

    floorplates_before = counters["building_floorplates"]
    for floor_index in range(floors):
        if counters["building_floorplates"] >= MAX_BUILDING_FLOORS:
            counters["interior_floor_budget_skipped"] += floors - floor_index
            break
        elevations = [base_z] * len(ring)
        vertices, triangles = polygon_surface_mesh(
            ring, elevations, origin, base_z,
            elevation_offset_m=floor_index * floor_height + 0.08,
        )
        add_mesh(
            buckets, "building_floors", center[0], center[1],
            vertices, triangles, tile_origin=origin,
        )
        counters["building_floorplates"] += 1
    generated_floorplates = counters["building_floorplates"] - floorplates_before
    counters["buildings_with_floorplates"] += 1 if generated_floorplates == floors else 0
    if generated_floorplates != floors:
        counters["buildings_missing_floorplates"] += 1
        return

    if floors <= 1:
        counters["single_floor_buildings"] += 1
        return
    if counters["stair_flights"] >= MAX_STAIR_FLIGHTS:
        counters["stair_budget_skipped"] += (floors - 1) * 2
        counters["buildings_without_stairs"] += 1
        counters["buildings_with_incomplete_stairs"] += 1
        return

    yaw, major_span, minor_span = building_axis(ring, center)
    # Two parallel flights plus the shared side clearance must fit across the footprint.
    stair_width = min(1.0, (minor_span - 0.30) / 2.04)
    stair_run = min(4.0, major_span - 1.50 * max(stair_width, 0.0))
    if stair_width < 0.72 or stair_run < 2.5:
        counters["stair_core_not_fit"] += 1
        counters["buildings_without_stairs"] += 1
        return

    ux, uy = math.cos(yaw), math.sin(yaw)
    vx, vy = -uy, ux
    half_lane = stair_width * 0.52
    first_center = (center[0] - vx * half_lane, center[1] - vy * half_lane)
    second_center = (center[0] + vx * half_lane, center[1] + vy * half_lane)
    mid_landing = (center[0] + ux * (stair_run * 0.5), center[1] + uy * (stair_run * 0.5))
    top_landing = (center[0] - ux * (stair_run * 0.5), center[1] - uy * (stair_run * 0.5))
    stair_yaw = math.degrees(yaw)
    if not (
        oriented_rectangle_fits(ring, first_center, stair_run, stair_width, stair_yaw)
        and oriented_rectangle_fits(ring, second_center, stair_run, stair_width, stair_yaw + 180.0)
        and oriented_rectangle_fits(ring, mid_landing, stair_width * 1.5, stair_width * 1.5, stair_yaw)
        and oriented_rectangle_fits(ring, top_landing, stair_width * 1.5, stair_width * 1.5, stair_yaw)
    ):
        counters["stair_core_outside_footprint"] += 1
        counters["buildings_without_stairs"] += 1
        return
    flights_built = 0
    for floor_index in range(floors - 1):
        if counters["stair_flights"] + 2 > MAX_STAIR_FLIGHTS:
            counters["stair_budget_skipped"] += (floors - 1 - floor_index) * 2
            break
        floor_base = base_z + floor_index * floor_height + 0.08
        first_vertices, first_triangles = staircase_mesh(
            first_center, floor_base, floor_height * 0.5, stair_run, stair_width,
            8, math.degrees(yaw), origin,
        )
        add_mesh(buckets, "building_stairs", first_center[0], first_center[1],
                 first_vertices, first_triangles, tile_origin=origin)
        second_vertices, second_triangles = staircase_mesh(
            second_center, floor_base + floor_height * 0.5, floor_height * 0.5,
            stair_run, stair_width, 8, math.degrees(yaw) + 180.0, origin,
        )
        add_mesh(buckets, "building_stairs", second_center[0], second_center[1],
                 second_vertices, second_triangles, tile_origin=origin)
        landing_x, landing_y = mid_landing
        add_horizontal_rect(
            buckets, "building_stairs", landing_x, landing_y,
            floor_base + floor_height * 0.5, stair_width * 1.5, stair_width * 1.5,
            math.degrees(yaw),
        )
        # Top landing connects this level's upper flight to the next level's first flight.
        landing_x, landing_y = top_landing
        add_horizontal_rect(
            buckets, "building_stairs", landing_x, landing_y,
            floor_base + floor_height, stair_width * 1.5, stair_width * 1.5,
            math.degrees(yaw),
        )
        counters["stair_flights"] += 2
        flights_built += 2
    expected_flights = (floors - 1) * 2
    if flights_built == expected_flights:
        counters["buildings_with_stairs"] += 1
    else:
        counters["buildings_with_incomplete_stairs"] += 1
    if flights_built == 0:
        counters["buildings_without_stairs"] += 1


def import_buildings(features, buckets, counters):
    counters["building_base_elevation_sources"] = Counter()
    counters["building_entrance_sources"] = Counter()
    counters["buildings_with_floorplates"] = 0
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "building":
            continue
        polygon = feature_polygon(props)
        if not polygon:
            counters["skipped_buildings"] += 1
            continue
        try:
            height = float(props.get("height_m") or 9.3)
            center = props.get("center_local_m") or polygon[0]
            origin = (
                math.floor(float(center[0]) / TILE_SIZE_M) * TILE_SIZE_M,
                math.floor(float(center[1]) / TILE_SIZE_M) * TILE_SIZE_M,
            )
            elevation_samples = props.get("surface_elevations_m")
            building_fallback_z = surface_z(props)
            facade_props = dict(props)
            if props.get("surface_model_kind") == "DSM":
                # DSM samples may be rooftop elevations. Use the explicitly tagged local road-grade estimate.
                building_fallback_z = float(
                    props.get("base_elevation_m")
                    if isinstance(props.get("base_elevation_m"), (int, float))
                    else (
                        float(props.get("surface_elevation_m")) - height
                        if isinstance(props.get("surface_elevation_m"), (int, float))
                        else 0.0
                    )
                )
                elevation_samples = [building_fallback_z] * len(polygon)
                facade_props["surface_elevation_m"] = building_fallback_z
                facade_props["surface_elevations_m"] = elevation_samples
            floor_count = int(round(float(props.get("levels") or height / 3.1)))
            floor_count = max(1, min(32, floor_count))
            normalized_ring, doorways, door_positions, door_source = select_building_doorways(polygon, props)
            interior_center = polygon_anchor(normalized_ring)
            vertices, triangles = extruded_building_mesh(
                polygon, elevation_samples, height, origin, building_fallback_z,
                doorway_edges=doorways,
            )
            add_mesh(buckets, "building_shell", center[0], center[1], vertices, triangles)
            counters["building_meshes"] += 1
            counters["building_floors_estimated"] += floor_count
            counters["building_base_elevation_sources"][str(props.get("base_elevation_source") or "surface_or_flat_fallback")] += 1
            counters["building_entrance_sources"][door_source] += 1
            add_building_entry_canopies(buckets, normalized_ring, door_positions, building_fallback_z, counters)
            add_building_interiors(
                buckets, normalized_ring, interior_center, origin, building_fallback_z,
                height, floor_count, counters,
            )
            add_facade_details(
                buckets, facade_props, normalized_ring,
                origin, height, counters
            )
        except Exception as exc:
            counters["skipped_buildings"] += 1
            counters["geometry_warnings"] += 1
            unreal.log_warning("RIDGE skipped malformed building " + str(props.get("osm_id", "")) + ": " + str(exc))
        if counters["building_meshes"] >= MAX_BUILDINGS:
            break


def import_roads_and_rail(features, buckets, counters):
    for feature in features:
        props = feature.get("properties") or {}
        category = props.get("category")
        if category not in {"road", "rail"}:
            continue
        path = feature_line(props)
        if len(path) < 2:
            continue
        tags = props.get("tags") or {}
        heights = props.get("surface_elevations_m") or []
        if len(heights) != len(path):
            heights = [surface_z(props)] * len(path)

        if category == "road":
            if tags.get("tunnel") in {"yes", "true", "1"} or tags.get("covered") in {"yes", "true", "1"}:
                counters["road_tunnels_not_drawn_at_surface"] += 1
                continue
            width = float(props.get("width_m") or 6.0)
            road_class = props.get("road_class") or tags.get("highway") or "unclassified"
            is_bridge = tags.get("bridge") not in {None, "", "no", "false", "0"}
            layer_value = tags.get("layer")
            try:
                layer_number = max(1, min(4, abs(int(layer_value)))) if layer_value is not None else 1
            except (TypeError, ValueError):
                layer_number = 1
            is_dtm = props.get("surface_model_kind") == "DTM"
            # A DTM reveals ground below a bridge. A DSM may already sample its deck surface.
            bridge_clearance = (4.5 * layer_number) if is_bridge and is_dtm else 0.06
            travelled_m = 0.0
            next_lamp_m = 28.0
            next_pier_m = 18.0
            for index in range(len(path) - 1):
                if counters["road_segments"] >= MAX_ROAD_SEGMENTS:
                    break
                a, b = path[index], path[index + 1]
                dx = float(b[0]) - float(a[0])
                dy = float(b[1]) - float(a[1])
                segment_length = math.hypot(dx, dy)
                if segment_length < 1.0:
                    travelled_m += segment_length
                    continue
                mid_x = (float(a[0]) + float(b[0])) * 0.5
                mid_y = (float(a[1]) + float(b[1])) * 0.5
                origin = (
                    math.floor(mid_x / TILE_SIZE_M) * TILE_SIZE_M,
                    math.floor(mid_y / TILE_SIZE_M) * TILE_SIZE_M,
                )
                deck_offset = bridge_clearance
                verts, tris = road_strip_mesh(
                    [a, b], [heights[index], heights[index + 1]],
                    width, origin, surface_z(props), vertical_offset_m=deck_offset
                )
                add_mesh(buckets, "bridges" if is_bridge else "roads",
                         mid_x, mid_y, verts, tris)
                counters["road_segments"] += 1

                if is_bridge:
                    counters["bridge_segments"] += 1
                    for side in (-1.0, 1.0):
                        add_vertical_barrier(
                            buckets, "bridge_railings", a, b,
                            float(heights[index]) + deck_offset,
                            float(heights[index + 1]) + deck_offset,
                            side * (width * 0.5 + 0.05), 1.05, origin
                        )
                    if bridge_clearance > 1.0:
                        while travelled_m + segment_length >= next_pier_m:
                            t = (next_pier_m - travelled_m) / segment_length
                            px = float(a[0]) + dx * t
                            py = float(a[1]) + dy * t
                            base_z = float(heights[index]) + (float(heights[index + 1]) - float(heights[index])) * t
                            add_vertical_cylinder(
                                buckets, "bridge_piers", px, py, base_z,
                                max(0.28, min(0.48, width * 0.055)),
                                bridge_clearance, sides=10
                            )
                            counters["bridge_piers"] += 1
                            next_pier_m += 18.0

                if road_class in ROAD_CLASSES_WITH_SIDEWALKS:
                    for side in (-1.0, 1.0):
                        sv, st = road_strip_mesh(
                            [a, b], [heights[index], heights[index + 1]],
                            1.7, origin, surface_z(props),
                            lateral_offset_m=side * (width * 0.5 + 0.95),
                            vertical_offset_m=deck_offset + 0.18,
                        )
                        add_mesh(buckets, "sidewalks", mid_x, mid_y, sv, st)
                        counters["sidewalk_segments"] += 1

                if road_class in MAJOR_ROAD_CLASSES:
                    mv, mt = road_strip_mesh(
                        [a, b], [heights[index], heights[index + 1]],
                        0.12, origin, surface_z(props), vertical_offset_m=deck_offset + 0.145,
                    )
                    add_mesh(buckets, "road_markings", mid_x, mid_y, mv, mt)

                # Place streetlights at measured intervals, offset perpendicular to the road.
                if road_class in {"trunk", "primary", "secondary"} and int(props.get("osm_id", 0)) % 3 == 0:
                    while (
                        counters["streetlights"] < MAX_STREETLIGHTS
                        and travelled_m + segment_length >= next_lamp_m
                    ):
                        t = (next_lamp_m - travelled_m) / segment_length
                        nx, ny = -dy / segment_length, dx / segment_length
                        along_x = float(a[0]) + dx * t
                        along_y = float(a[1]) + dy * t
                        lamp_offset = width * 0.5 + 1.8
                        px = along_x + nx * lamp_offset
                        py = along_y + ny * lamp_offset
                        lamp_z = float(heights[index]) + (float(heights[index + 1]) - float(heights[index])) * t + deck_offset
                        add_vertical_cylinder(buckets, "streetlights", px, py, lamp_z, 0.095, 6.0)
                        add_vertical_cylinder(
                            buckets, "streetlights", px + nx * 0.72, py + ny * 0.72,
                            lamp_z + 5.65, 0.12, 0.16
                        )
                        counters["streetlights"] += 1
                        next_lamp_m += 40.0
                travelled_m += segment_length

        else:
            if tags.get("tunnel") in {"yes", "true", "1"} or tags.get("location") == "underground":
                counters["underground_rail_skipped"] += 1
                continue
            for index in range(len(path) - 1):
                a, b = path[index], path[index + 1]
                mid_x = (float(a[0]) + float(b[0])) * 0.5
                mid_y = (float(a[1]) + float(b[1])) * 0.5
                origin = (
                    math.floor(mid_x / TILE_SIZE_M) * TILE_SIZE_M,
                    math.floor(mid_y / TILE_SIZE_M) * TILE_SIZE_M,
                )
                segment = [a, b]
                segment_z = [heights[index], heights[index + 1]]
                for offset in (-0.7175, 0.7175):
                    rv, rt = road_strip_mesh(segment, segment_z, 0.14, origin, surface_z(props),
                                             lateral_offset_m=offset, vertical_offset_m=0.23)
                    add_mesh(buckets, "rail", mid_x, mid_y, rv, rt)
                bed_v, bed_t = road_strip_mesh(segment, segment_z, 1.9, origin, surface_z(props),
                                               vertical_offset_m=0.12)
                add_mesh(buckets, "rail", mid_x, mid_y, bed_v, bed_t)
                counters["rail_segments"] += 1



def import_green_water(features, buckets, counters):
    for feature in features:
        props = feature.get("properties") or {}
        kind = props.get("category")
        if kind not in {"green", "water", "waterway"}:
            continue
        if kind == "waterway":
            path = feature_line(props)
            if len(path) < 2:
                continue
            elevations = props.get("surface_elevations_m") or []
            if len(elevations) != len(path):
                elevations = [surface_z(props)] * len(path)
            width = float(props.get("width_m") or 2.0)
            for index in range(len(path) - 1):
                a, b = path[index], path[index + 1]
                mid_x = (float(a[0]) + float(b[0])) * 0.5
                mid_y = (float(a[1]) + float(b[1])) * 0.5
                origin = (
                    math.floor(mid_x / TILE_SIZE_M) * TILE_SIZE_M,
                    math.floor(mid_y / TILE_SIZE_M) * TILE_SIZE_M,
                )
                vertices, triangles = road_strip_mesh(
                    [a, b], [elevations[index], elevations[index + 1]],
                    width, origin, surface_z(props), vertical_offset_m=0.16,
                )
                add_mesh(buckets, "water", mid_x, mid_y, vertices, triangles)
                counters["waterway_segments"] += 1
            continue
        polygon = feature_polygon(props)
        if not polygon:
            continue
        center = props.get("center_local_m") or polygon[0]
        origin = (
            math.floor(float(center[0]) / TILE_SIZE_M) * TILE_SIZE_M,
            math.floor(float(center[1]) / TILE_SIZE_M) * TILE_SIZE_M,
        )
        try:
            vertices, triangles = polygon_surface_mesh(
                polygon,
                props.get("surface_elevations_m"),
                origin,
                surface_z(props),
                elevation_offset_m=0.18 if kind == "water" else 0.02,
            )
            add_mesh(buckets, "green" if kind == "green" else "water",
                     center[0], center[1], vertices, triangles)
            counters["green_surfaces" if kind == "green" else "water_surfaces"] += 1
        except Exception as exc:
            counters["geometry_warnings"] += 1
            unreal.log_warning("RIDGE skipped invalid " + kind + " polygon " +
                               str(props.get("osm_id", "")) + ": " + str(exc))


def import_trees_poi(features, buckets, counters):
    for feature in features:
        props = feature.get("properties") or {}
        kind = props.get("category")
        if kind == "tree":
            if counters["tree_proxies"] >= MAX_TREES:
                continue
            point = props.get("local_geometry")
            if not isinstance(point, list) or len(point) < 2 or not isinstance(point[0], (int, float)):
                continue
            x, y, z = float(point[0]), float(point[1]), surface_z(props)
            add_vertical_cylinder(buckets, "trees", x, y, z, 0.16, 2.25)
            add_ellipsoid(buckets, "trees", x, y, z + 3.15, 1.7, 1.55, 1.75)
            counters["tree_proxies"] += 1
        elif kind == "poi" or (kind == "building" and props.get("poi_kind")):
            if counters["poi_anchors"] >= MAX_POI:
                continue
            local = props.get("center_local_m") or props.get("local_geometry")
            if not isinstance(local, list) or len(local) < 2:
                continue
            if not isinstance(local[0], (int, float)):
                continue
            x, y = float(local[0]), float(local[1])
            z = (
                float(props.get("base_elevation_m"))
                if kind == "building" and isinstance(props.get("base_elevation_m"), (int, float))
                else surface_z(props)
            )
            tags = props.get("tags") or {}
            is_bus_stop = (
                props.get("poi_kind") in {"bus_stop", "platform"}
                or tags.get("highway") == "bus_stop"
                or tags.get("public_transport") == "platform"
            )
            if is_bus_stop and counters["bus_shelters"] < 1500 and tags.get("shelter", "yes") != "no":
                try:
                    shelter_yaw = float(str(tags.get("direction", "0")).replace("°", ""))
                except (TypeError, ValueError):
                    shelter_yaw = 0.0
                add_bus_shelter(buckets, x, y, z, shelter_yaw)
                counters["bus_shelters"] += 1
            # Low-profile location anchor; final map labels and POI interaction are separate gameplay systems.
            add_vertical_cylinder(buckets, "poi", x, y, z + 0.05, 0.28, 1.8)
            counters["poi_anchors"] += 1


def ensure_materials():
    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    materials = {}
    folder = "/Game/Materials/RIDGE_World"
    if not unreal.EditorAssetLibrary.does_directory_exist(folder):
        unreal.EditorAssetLibrary.make_directory(folder)

    for kind, (name, rgb, roughness) in MATERIAL_SPECS.items():
        asset_path = folder + "/" + name
        material = unreal.EditorAssetLibrary.load_asset(asset_path)
        if material is None:
            material = asset_tools.create_asset(
                name, folder, unreal.Material, unreal.MaterialFactoryNew()
            )
            if material is None:
                raise RuntimeError("Could not create material asset " + asset_path)
            color_expr = unreal.MaterialEditingLibrary.create_material_expression(
                material, unreal.MaterialExpressionConstant3Vector, -360, 0
            )
            color_expr.set_editor_property(
                "constant", unreal.LinearColor(float(rgb[0]), float(rgb[1]), float(rgb[2]), 1.0)
            )
            if not unreal.MaterialEditingLibrary.connect_material_property(
                color_expr, "", unreal.MaterialProperty.MP_BASE_COLOR
            ):
                raise RuntimeError("Could not connect Base Color for " + name)
            rough_expr = unreal.MaterialEditingLibrary.create_material_expression(
                material, unreal.MaterialExpressionConstant, -360, 180
            )
            rough_expr.set_editor_property("r", float(roughness))
            unreal.MaterialEditingLibrary.connect_material_property(
                rough_expr, "", unreal.MaterialProperty.MP_ROUGHNESS
            )
            errors = unreal.MaterialEditingLibrary.recompile_material(material)
            if errors:
                unreal.log_warning("RIDGE material compile warning for " + name + ": " + str(errors))
            unreal.EditorAssetLibrary.save_asset(asset_path, only_if_is_dirty=False)
        materials[kind] = material
    return materials



def partition_buckets_to_world_tiles(buckets, clip_bounds_m):
    """Clip generated surfaces to the buffered gameplay extent, then to 256 m cells."""
    normalized = {}
    totals = Counter()
    totals["source_bucket_count"] = len(buckets)
    totals["world_clip_bounds_local_m"] = dict(clip_bounds_m)
    for (source_tx, source_ty, kind), bucket in list(buckets.items()):
        origin = bucket["origin"]
        clipped_vertices, clipped_triangles, clip_stats = clip_triangle_mesh_to_bounds(
            bucket["vertices"],
            bucket["triangles"],
            origin,
            clip_bounds_m,
        )
        totals["source_input_triangles"] += clip_stats["input_triangles"]
        totals["clip_output_triangles"] += clip_stats["output_triangles"]
        totals["clip_modified_input_triangles"] += clip_stats["clipped_input_triangles"]
        totals["clip_dropped_outside_triangles"] += clip_stats["dropped_outside_triangles"]
        totals["clip_dropped_degenerate_triangles"] += clip_stats["dropped_degenerate_triangles"]
        if not clipped_triangles:
            continue
        split, stats = split_triangle_mesh_by_tiles(
            clipped_vertices,
            clipped_triangles,
            TILE_SIZE_M,
            origin,
        )
        for metric in (
            "input_triangles",
            "output_triangles",
            "split_input_triangles",
            "dropped_degenerate_triangles",
        ):
            totals[metric] += stats[metric]
        totals["max_tiles_per_triangle"] = max(
            totals["max_tiles_per_triangle"], stats["max_tiles_per_triangle"]
        )
        for (tx, ty), part in split.items():
            key = (tx, ty, kind)
            if key not in normalized:
                normalized[key] = {
                    "vertices": [],
                    "triangles": [],
                    "origin": (tx * TILE_SIZE_M, ty * TILE_SIZE_M),
                }
            merge_mesh(
                normalized[key]["vertices"],
                normalized[key]["triangles"],
                part["vertices"],
                part["triangles"],
            )

    buckets.clear()
    buckets.update(normalized)
    totals["output_tile_count"] = len({(tx, ty) for tx, ty, _ in buckets})
    totals["output_bucket_count"] = len(buckets)

    world_clip_vertex_count = 0
    world_clip_outside_vertex_count = 0
    min_x = float(clip_bounds_m["min_x_m"])
    min_y = float(clip_bounds_m["min_y_m"])
    max_x = float(clip_bounds_m["max_x_m"])
    max_y = float(clip_bounds_m["max_y_m"])
    for bucket in buckets.values():
        origin_x, origin_y = bucket["origin"]
        for vertex in bucket["vertices"]:
            world_clip_vertex_count += 1
            world_x = origin_x + float(vertex[0]) / 100.0
            world_y = origin_y + float(vertex[1]) / 100.0
            if (
                world_x < min_x - 1e-4 or world_x > max_x + 1e-4
                or world_y < min_y - 1e-4 or world_y > max_y + 1e-4
            ):
                world_clip_outside_vertex_count += 1

    totals["world_clip_vertex_count"] = world_clip_vertex_count
    totals["world_clip_outside_vertex_count"] = world_clip_outside_vertex_count
    if world_clip_outside_vertex_count:
        raise RuntimeError(
            "Generated geometry contains vertices outside the buffered world clip bounds: "
            + str(world_clip_outside_vertex_count)
        )
    totals["all_meshes_clipped_to_tile_bounds"] = True
    totals["all_meshes_clipped_to_world_bounds"] = True
    return dict(totals)

def ensure_hlod_layer():
    """Create or refresh the Saburtalo simplified-mesh HLOD layer asset."""
    if not unreal.EditorAssetLibrary.does_directory_exist(HLOD_LAYER_FOLDER):
        if not unreal.EditorAssetLibrary.make_directory(HLOD_LAYER_FOLDER):
            raise RuntimeError("Could not create HLOD asset folder: " + HLOD_LAYER_FOLDER)

    layer = unreal.EditorAssetLibrary.load_asset(HLOD_LAYER_ASSET_PATH)
    if layer is None:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        factory = unreal.HLODLayerFactory()
        layer = asset_tools.create_asset(
            HLOD_LAYER_NAME,
            HLOD_LAYER_FOLDER,
            unreal.HLODLayer,
            factory,
        )
    if layer is None:
        raise RuntimeError("Could not create or load the Saburtalo HLOD Layer asset")

    layer_type = getattr(unreal.HLODLayerType, "MESH_SIMPLIFY", None)
    if layer_type is None:
        raise RuntimeError("UE 5.8 Python API does not expose HLODLayerType.MESH_SIMPLIFY")

    layer.set_editor_property("layer_type", layer_type)
    layer.set_editor_property("cell_size", HLOD_CELL_SIZE_CM)
    layer.set_editor_property("loading_range", HLOD_LOADING_RANGE_CM)
    layer.set_editor_property("is_spatially_loaded", True)

    builder_settings = layer.get_editor_property("hlod_builder_settings")
    if builder_settings is None:
        raise RuntimeError("Simplified-mesh HLOD builder settings were not initialized")
    proxy_settings = builder_settings.get_editor_property("mesh_simplify_settings")
    if proxy_settings is None:
        raise RuntimeError("Simplified-mesh proxy settings are unavailable")

    # Far proxies are presentation-only; physics remains on the source actors.
    proxy_settings.set_editor_property("create_collision", False)
    proxy_settings.set_editor_property("allow_distance_field", False)
    proxy_settings.set_editor_property("support_ray_tracing", False)
    builder_settings.set_editor_property("mesh_simplify_settings", proxy_settings)

    if not unreal.EditorAssetLibrary.save_asset(
        HLOD_LAYER_ASSET_PATH, only_if_is_dirty=False
    ):
        raise RuntimeError("Could not save the Saburtalo HLOD Layer asset")
    return layer


def spawn_mesh_chunks(actor_api, mesh_class, buckets, materials, report, build_id, hlod_layer):
    emitted = 0
    total_vertices = 0
    total_triangles = 0
    collision_batches = 0
    navigation_batches = 0
    batches_by_surface = Counter()
    collision_surfaces = {
        "building_shell",
        "building_floors",
        "building_stairs",
        "roads",
        "bridges",
        "bridge_piers",
        "sidewalks",
        "rail",
        "green",
    }
    navigation_surfaces = {
        "building_shell",
        "building_floors",
        "building_stairs",
        "roads",
        "bridges",
        "sidewalks",
        "green",
    }
    for key in sorted(buckets.keys()):
        tx, ty, kind = key
        bucket = buckets[key]
        vertices = bucket["vertices"]
        triangles = bucket["triangles"]
        if len(vertices) < 3 or len(triangles) < 3:
            continue
        origin = bucket["origin"]
        tile_extent_cm = TILE_SIZE_M * 100.0
        if any(
            vertex[0] < -0.1 or vertex[0] > tile_extent_cm + 0.1
            or vertex[1] < -0.1 or vertex[1] > tile_extent_cm + 0.1
            for vertex in vertices
        ):
            raise RuntimeError(
                "WorldBuild emitted geometry outside its World Partition tile bounds: "
                + str(key)
            )

        mesh_batches = split_mesh_into_batches(
            vertices,
            triangles,
            MAX_VERTICES_PER_MESH_ACTOR,
            MAX_TRIANGLES_PER_MESH_ACTOR,
        )
        collision = kind in collision_surfaces
        affects_navigation = collision and kind in navigation_surfaces
        include_in_hlod = kind in HLOD_SOURCE_SURFACES
        for part_index, (batch_vertices, batch_triangles) in enumerate(mesh_batches):
            actor = actor_api.spawn_actor_from_class(
                mesh_class,
                unreal.Vector(origin[0] * 100.0, origin[1] * 100.0, 0.0),
                unreal.Rotator(0.0, 0.0, 0.0),
            )
            if actor is None:
                raise RuntimeError("Could not spawn procedural world chunk " + str(key))
            suffix = "_P" + str(part_index + 1).zfill(3)
            actor.set_actor_label(
                "RIDGE_" + kind.upper() + "_X" + str(tx) + "_Y" + str(ty) + suffix,
                mark_dirty=True,
            )
            actor.set_editor_property("tags", [
                unreal.Name(RUN_TAG),
                unreal.Name("RIDGE_BUILD_ID:" + str(build_id)),
                unreal.Name("RIDGE_SURFACE:" + kind.upper()),
                unreal.Name("RIDGE_TILE:" + str(tx) + ":" + str(ty)),
                unreal.Name("RIDGE_MESH_BATCH:" + str(part_index + 1)),
            ])
            actor.set_editor_property("is_spatially_loaded", True)
            actor.set_editor_property("enable_auto_lod_generation", include_in_hlod)
            actor.set_editor_property("hlod_layer", hlod_layer if include_in_hlod else None)
            procedural_component = actor.get_editor_property("procedural_mesh")
            if procedural_component is None:
                actor_api.destroy_actor(actor)
                raise RuntimeError("ProceduralMeshComponent is missing on " + str(key) + suffix)
            procedural_component.set_editor_property(
                "enable_auto_lod_generation", include_in_hlod
            )
            batching_policy = getattr(unreal.HLODBatchingPolicy, "NONE", None)
            if batching_policy is None:
                actor_api.destroy_actor(actor)
                raise RuntimeError("UE 5.8 Python API does not expose HLODBatchingPolicy.NONE")
            procedural_component.set_editor_property("hlod_batching_policy", batching_policy)
            actor.set_world_material(materials.get(kind))
            vertices_ue = [
                unreal.Vector(float(v[0]), float(v[1]), float(v[2]))
                for v in batch_vertices
            ]
            success = actor.build_world_mesh(
                vertices_ue,
                [int(i) for i in batch_triangles],
                collision,
                affects_navigation,
            )
            if not success:
                actor_api.destroy_actor(actor)
                raise RuntimeError("Procedural mesh build failed for chunk " + str(key) + suffix)
            emitted += 1
            batches_by_surface[kind] += 1
            collision_batches += 1 if collision else 0
            navigation_batches += 1 if affects_navigation else 0
            total_vertices += len(batch_vertices)
            total_triangles += len(batch_triangles) // 3

    report["mesh_chunk_count"] = emitted
    report["mesh_actor_batch_count"] = emitted
    report["mesh_vertex_count"] = total_vertices
    report["mesh_triangle_count"] = total_triangles
    report["mesh_batches_by_surface"] = dict(batches_by_surface)
    report["collision_batch_count"] = collision_batches
    report["navigation_batch_count"] = navigation_batches
    report["mesh_batch_limits"] = {
        "max_vertices_per_actor": MAX_VERTICES_PER_MESH_ACTOR,
        "max_triangles_per_actor": MAX_TRIANGLES_PER_MESH_ACTOR,
    }
    report["hlod_source_actor_count"] = sum(
        count for kind, count in batches_by_surface.items()
        if kind in HLOD_SOURCE_SURFACES
    )
    report["hlod_source_batches_by_surface"] = {
        kind: count for kind, count in batches_by_surface.items()
        if kind in HLOD_SOURCE_SURFACES
    }
    report["hlod_layer"] = {
        "asset": HLOD_LAYER_ASSET_PATH,
        "type": "MeshSimplify",
        "source_component_class": "UProceduralMeshComponent",
        "standard_mesh_simplify_compatibility": "REVIEW_REQUIRED",
        "compatibility_note": (
            "The generated source batches use UProceduralMeshComponent. "
            "Stock Mesh Simplify eligibility and actual proxy output must be verified "
            "in UE 5.8; a persistent static-mesh bake or custom HLOD builder may be required."
        ),
        "cell_size_cm": HLOD_CELL_SIZE_CM,
        "loading_range_cm": HLOD_LOADING_RANGE_CM,
        "proxy_collision": False,
        "proxy_distance_field": False,
        "proxy_ray_tracing": False,
        "status": "SOURCE_ASSIGNED_COMPATIBILITY_UNVERIFIED",
    }



def ensure_environment(actor_api, actor_class_name, label, location, rotation=None):
    try:
        actor_class = getattr(unreal, actor_class_name)
    except AttributeError:
        return False
    for actor in actor_api.get_all_level_actors():
        if ENV_TAG in actor_tags(actor) and actor.get_class() == actor_class:
            return False
    actor = actor_api.spawn_actor_from_class(
        actor_class,
        unreal.Vector(float(location[0]), float(location[1]), float(location[2])),
        rotation or unreal.Rotator(0.0, 0.0, 0.0),
    )
    if actor is None:
        return False
    actor.set_actor_label(label, mark_dirty=True)
    actor.set_editor_property("tags", [unreal.Name(ENV_TAG)])
    return True


def build_environment(actor_api):
    created = Counter()
    if ensure_environment(actor_api, "SkyAtmosphere", "RIDGE_SkyAtmosphere",
                          (0, 0, 0)):
        created["sky_atmosphere"] += 1
    if ensure_environment(actor_api, "DirectionalLight", "RIDGE_Sun",
                          (0, 0, 0), unreal.Rotator(-48.0, -32.0, 0.0)):
        created["directional_light"] += 1
    if ensure_environment(actor_api, "SkyLight", "RIDGE_SkyLight",
                          (0, 0, 0)):
        created["sky_light"] += 1
    if ensure_environment(actor_api, "ExponentialHeightFog", "RIDGE_AtmosphericHaze",
                          (0, 0, 0)):
        created["height_fog"] += 1
    # Tune environment component defaults only on actors created by this importer.
    for actor in actor_api.get_all_level_actors():
        if ENV_TAG not in actor_tags(actor):
            continue
        try:
            component = actor.get_component_by_class(unreal.DirectionalLightComponent)
            if component:
                component.set_editor_property("intensity", 65000.0)
                component.set_editor_property("light_color", unreal.LinearColor(1.0, 0.93, 0.82, 1.0))
                component.set_editor_property("use_temperature", False)
        except Exception:
            pass
        try:
            component = actor.get_component_by_class(unreal.ExponentialHeightFogComponent)
            if component:
                component.set_editor_property("fog_density", 0.0025)
                component.set_editor_property("fog_height_falloff", 0.22)
                component.set_editor_property("enable_volumetric_fog", False)
        except Exception:
            pass
    return dict(created)


def place_player_start(actor_api, features, build_id):
    # Keep the previously committed generated start until the new map generation is saved.
    def preserve_previous_generated_start():
        for previous_start in actor_api.get_all_level_actors():
            tags = actor_tags(previous_start)
            if (
                isinstance(previous_start, unreal.PlayerStart)
                and "RIDGE_SABURTALO_START" in tags
                and RUN_TAG in tags
            ):
                if "RIDGE_BUILD_ID:" + str(build_id) not in tags:
                    tags.append("RIDGE_BUILD_ID:" + str(build_id))
                    previous_start.set_editor_property("tags", [unreal.Name(tag) for tag in tags])
                return True
        return False

    has_user_start = any(
        isinstance(actor, unreal.PlayerStart) and "RIDGE_SABURTALO_START" not in actor_tags(actor)
        for actor in actor_api.get_all_level_actors()
    )
    if has_user_start:
        return "existing_player_start_preserved"

    best = None
    best_distance = float("inf")
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "road":
            continue
        path = feature_line(props)
        heights = props.get("surface_elevations_m") or []
        for index, point in enumerate(path[:-1]):
            x, y = float(point[0]), float(point[1])
            distance = x * x + y * y
            if distance < best_distance:
                best_distance = distance
                z = heights[index] if index < len(heights) and isinstance(heights[index], (int, float)) else surface_z(props)
                best = (x, y, float(z))
    if best is None:
        if preserve_previous_generated_start():
            return "previous_generated_start_preserved_no_road_candidate"
        return "no_road_spawn_candidate"
    actor = actor_api.spawn_actor_from_class(
        unreal.PlayerStart,
        unreal.Vector(best[0] * 100.0, best[1] * 100.0, (best[2] + 1.2) * 100.0),
        unreal.Rotator(0.0, 0.0, 0.0),
    )
    if actor is None:
        if preserve_previous_generated_start():
            return "previous_generated_start_preserved_spawn_failed"
        return "spawn_failed"
    actor.set_actor_label("RIDGE_SABURTALO_START", mark_dirty=True)
    actor.set_editor_property("tags", [
        unreal.Name(RUN_TAG),
        unreal.Name("RIDGE_BUILD_ID:" + str(build_id)),
        unreal.Name("RIDGE_SABURTALO_START"),
    ])
    return "created_near_world_origin_road"


def main():
    package = read_json(WORLD_PACKAGE)
    manifest = read_json(MANIFEST_PATH)
    package_validation = validate_world_package(package, manifest)
    if package_validation["status"] == "FAIL":
        raise RuntimeError(
            "GeoJSON package validation failed before any map mutation: "
            + json.dumps(package_validation, ensure_ascii=False)
        )
    if package_validation["warnings"]:
        for warning in package_validation["warnings"]:
            unreal.log_warning("RIDGE WorldBuild package QA: " + str(warning))

    features = package.get("features") or []
    if not features:
        raise RuntimeError("No GIS features in world package. Run prepare_saburtalo_world.py first.")

    # Prepare HLOD assets only after source GIS validation and before map mutation.
    hlod_layer = ensure_hlod_layer()
    map_action = ensure_target_map()
    actor_api = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    mesh_class = unreal.load_class(None, "/Script/RIDGE.RidgeWorldMeshActor")
    if mesh_class is None:
        raise RuntimeError(
            "RidgeWorldMeshActor class is not loaded. Compile RIDGE Game/Editor targets in UE 5.8 first."
        )

    build_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    counters = Counter()
    buckets = {}

    import_buildings(features, buckets, counters)
    import_roads_and_rail(features, buckets, counters)
    import_green_water(features, buckets, counters)
    import_trees_poi(features, buckets, counters)
    clip_bounds = package["metadata"]["world_clip_bounds_local_m"]
    tile_partition_report = partition_buckets_to_world_tiles(buckets, clip_bounds)

    materials = ensure_materials()
    result = {
        "schema": "ridge.saburtalo.unreal-import-report.v3",
        "status": "PROCEDURAL_MESH_GREYBOX_IMPORTED",
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "build_id": build_id,
        "map": MAP_PATH,
        "map_action": map_action,
        "world_partition": True,
        "world_partition_tile_size_m": TILE_SIZE_M,
        "tile_partition": tile_partition_report,
        "removed_previous_import_actors": 0,
        "input_feature_count": len(features),
        "package_validation": {
            "status": package_validation["status"],
            "feature_count": package_validation["feature_count"],
            "unique_osm_ids": package_validation.get("unique_osm_ids", 0),
            "warnings": package_validation["warnings"],
        },
        "counters": dict(counters),
        "material_assets": {
            kind: material.get_path_name() if material else None
            for kind, material in materials.items()
        },
        "limitations": [
            "Geometry is based on OpenStreetMap mapping coverage; missing features require data completion.",
            "Building heights, floor counts and road widths are estimates unless explicitly tagged.",
            "Building interior floorplates and stair flights are generated as blockout geometry; only buildings counted in buildings_with_floorplates and buildings_with_stairs have complete generated floor/stair coverage. Generated entrances are clearly tagged and are not verified real doors.",
            "Copernicus GLO-30 is broad terrain data; fine road crowns, ramps, stairs and foundations need survey corrections.",
            "Landscape heightmap import is a separate editor step and must use the matching DEM used for GIS elevation samples.",
            "Interior walls, room layouts, furniture, lifts, fire egress, accessibility verification, and server-authoritative building interaction remain separate systems.",
            "World Partition HLOD Layer assignment is configured, but current source batches use UProceduralMeshComponent; stock Mesh Simplify compatibility, real proxy asset generation and Editor/PIE visual QA remain unverified. A static-mesh bake or custom HLOD builder may be required."
        ],
    }
    # Stage the new generation alongside the previous committed import.
    spawn_mesh_chunks(actor_api, mesh_class, buckets, materials, result, build_id, hlod_layer)
    result["environment_actors_created"] = build_environment(actor_api)
    result["player_start"] = place_player_start(actor_api, features, build_id)

    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    staged_save = unreal.EditorLoadingAndSavingUtils.save_current_level()
    if not staged_save:
        raise RuntimeError(
            "New world generation could not be staged to disk. The previous imported world was preserved."
        )

    # Commit only after the staged save succeeds; any earlier failure leaves the old world intact.
    result["removed_previous_import_actors"] = clear_previous_import(actor_api, build_id)
    saved = unreal.EditorLoadingAndSavingUtils.save_current_level()
    if not saved:
        raise RuntimeError(
            "The new world generation was staged, but old-generation cleanup could not be committed. "
            "The saved map still contains the previous and new tagged generations; rerun the importer to reconcile."
        )
    with open(REPORT_PATH, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    unreal.log("RIDGE Saburtalo World Partition import completed: " + json.dumps(result, ensure_ascii=False))
    unreal.log("WorldBuild QA report: " + REPORT_PATH)


main()
