# RIDGE Saburtalo editor-only blockout importer.
# Run from Unreal Editor: Tools -> Execute Python Script.
# This is an authoring script; it is not a runtime gameplay dependency.

import json
import math
import os
from collections import Counter
from datetime import datetime, timezone

import unreal

RUN_TAG = "RIDGE_WORLD_BUILD_SABURTALO"
MAP_PATH = "/Game/Maps/Saburtalo_Blockout/SB_Blockout_01"
CUBE_PATH = "/Engine/BasicShapes/Cube"
SPHERE_PATH = "/Engine/BasicShapes/Sphere"
MAX_BUILDINGS = 6000
MAX_ROAD_SEGMENTS = 6000
MAX_SIDEWALK_SEGMENTS = 9000
MAX_GREEN_AREAS = 600
MAX_POI = 1000
MAX_TREES = 1000
MAX_RAIL_SEGMENTS = 1500
CM_PER_M = 100.0


def project_root():
    return unreal.Paths.project_dir()


def project_file(*parts):
    return os.path.join(project_root(), *parts)


def read_json(path):
    if not os.path.isfile(path):
        raise RuntimeError("Required file is missing: " + path)
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def editor_actor_subsystem():
    subsystem_type = getattr(unreal, "EditorActorSubsystem", None)
    if subsystem_type is not None:
        return unreal.get_editor_subsystem(subsystem_type)
    raise RuntimeError("UE 5.8 EditorActorSubsystem is unavailable. Check editor scripting support.")


def ensure_target_map():
    editor = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    asset_path = MAP_PATH + ".SB_Blockout_01"
    if unreal.EditorAssetLibrary.does_asset_exist(asset_path):
        if not editor.load_level(MAP_PATH):
            raise RuntimeError("Could not load " + MAP_PATH)
        return "loaded_existing"
    # Avoid losing work in an open map. Save dirty packages before switching to a new map.
    saved = unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    if not saved:
        raise RuntimeError("Could not save dirty editor packages; refusing to switch maps.")
    if not editor.new_level(MAP_PATH, True):
        raise RuntimeError("Could not create World Partition map " + MAP_PATH)
    return "created_world_partition"


def tagged_for_this_import(actor):
    try:
        tags = actor.get_editor_property("tags")
        return any(str(tag) == RUN_TAG for tag in tags)
    except Exception:
        return False


def clear_previous_import(actor_api):
    removed = 0
    for actor in actor_api.get_all_level_actors():
        if tagged_for_this_import(actor):
            if actor_api.destroy_actor(actor):
                removed += 1
    return removed


def make_actor(actor_api, mesh, x_m, y_m, z_m, length_m, width_m, height_m, yaw=0.0, label="RIDGE_PROXY", kind="GENERIC", osm_id=""):
    actor = actor_api.spawn_actor_from_class(
        unreal.StaticMeshActor,
        unreal.Vector(x_m * CM_PER_M, y_m * CM_PER_M, z_m * CM_PER_M),
        unreal.Rotator(0.0, yaw, 0.0),
    )
    if actor is None:
        raise RuntimeError("Failed to spawn StaticMeshActor: " + label)
    component = actor.get_editor_property("static_mesh_component")
    component.set_static_mesh(mesh)
    if kind.startswith(("GREEN", "WATER", "POI", "TREE")):
        component.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    actor.set_actor_scale3d(unreal.Vector(
        max(length_m, 0.05),
        max(width_m, 0.05),
        max(height_m, 0.05),
    ))
    actor.set_actor_label(str(label)[:96], mark_dirty=True)
    actor.set_editor_property("tags", [
        unreal.Name(RUN_TAG),
        unreal.Name("RIDGE:" + kind),
        unreal.Name("OSM:" + str(osm_id)),
    ])
    return actor


def polygon_box(points):
    pts = [(float(p[0]), float(p[1])) for p in points[:-1] if len(p) >= 2]
    if len(pts) < 3:
        return None
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    cxx = sum((p[0] - cx) ** 2 for p in pts) / len(pts)
    cyy = sum((p[1] - cy) ** 2 for p in pts) / len(pts)
    cxy = sum((p[0] - cx) * (p[1] - cy) for p in pts) / len(pts)
    angle = 0.5 * math.atan2(2.0 * cxy, cxx - cyy)
    ux, uy = math.cos(angle), math.sin(angle)
    vx, vy = -uy, ux
    pu = [p[0] * ux + p[1] * uy for p in pts]
    pv = [p[0] * vx + p[1] * vy for p in pts]
    min_u, max_u = min(pu), max(pu)
    min_v, max_v = min(pv), max(pv)
    center_u = (min_u + max_u) * 0.5
    center_v = (min_v + max_v) * 0.5
    center_x = center_u * ux + center_v * vx
    center_y = center_u * uy + center_v * vy
    length = max_u - min_u
    width = max_v - min_v
    yaw = math.degrees(angle)
    if width > length:
        length, width = width, length
        yaw += 90.0
    return center_x, center_y, max(length, 2.0), max(width, 2.0), yaw


def points_for_feature(props):
    local = props.get("local_geometry")
    if not isinstance(local, list):
        return []
    if local and isinstance(local[0], (int, float)):
        return [local]
    if local and isinstance(local[0], list) and len(local[0]) >= 2 and isinstance(local[0][0], (int, float)):
        return local
    if local and isinstance(local[0], list):
        return local[0]
    return []


def ground_elevation(props, point_index=None):
    samples = props.get("ground_elevations_m")
    if isinstance(samples, list) and samples:
        if point_index is not None and 0 <= point_index < len(samples):
            value = samples[point_index]
            if isinstance(value, (int, float)):
                return float(value)
        values = [float(v) for v in samples if isinstance(v, (int, float))]
        if values:
            values.sort()
            return values[len(values) // 2]
    value = props.get("ground_elevation_m")
    return float(value) if isinstance(value, (int, float)) else 0.0


def feature_name(props, fallback):
    tags = props.get("tags") or {}
    name = tags.get("name") or tags.get("name:ka") or tags.get("ref") or fallback
    return str(name).replace("/", "-").replace("\\", "-")[:70]


def create_buildings(actor_api, cube, features, spawned):
    count = 0
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "building":
            continue
        rings = props.get("local_geometry") or []
        if not rings or not isinstance(rings[0], list):
            continue
        box = polygon_box(rings[0])
        if not box:
            continue
        x, y, length, width, yaw = box
        height = float(props.get("height_m") or 9.3)
        base_z = ground_elevation(props)
        osm_id = str(props.get("osm_id", ""))
        label = "BLDG_" + feature_name(props, osm_id)
        make_actor(
            actor_api, cube, x, y, base_z + height * 0.5,
            length, width, height, yaw, label, "BUILDING_MASSING", osm_id,
        )
        count += 1
        if count >= MAX_BUILDINGS:
            break
    spawned["building_massing"] = count


def create_roads(actor_api, cube, features, spawned):
    road_count = 0
    sidewalk_count = 0
    classes_with_sidewalks = {
        "primary", "secondary", "tertiary", "residential",
        "unclassified", "service", "living_street",
    }
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "road":
            continue
        path = points_for_feature(props)
        if len(path) < 2:
            continue
        tags = props.get("tags") or {}
        width = max(1.2, float(props.get("width_m") or 6.0))
        road_class = props.get("road_class") or tags.get("highway") or "unclassified"
        osm_id = str(props.get("osm_id", ""))
        name = feature_name(props, osm_id)
        elevations = props.get("ground_elevations_m") or []
        for index in range(len(path) - 1):
            p1, p2 = path[index], path[index + 1]
            dx, dy = float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1])
            length = math.hypot(dx, dy)
            if length < 2.0:
                continue
            mx, my = (float(p1[0]) + float(p2[0])) * 0.5, (float(p1[1]) + float(p2[1])) * 0.5
            z1 = float(elevations[index]) if index < len(elevations) else ground_elevation(props)
            z2 = float(elevations[index + 1]) if index + 1 < len(elevations) else ground_elevation(props)
            z = (z1 + z2) * 0.5 + 0.04
            yaw = math.degrees(math.atan2(dy, dx))
            make_actor(
                actor_api, cube, mx, my, z,
                length, width, 0.18, yaw,
                "ROAD_" + road_class + "_" + str(road_count),
                "ROAD_" + str(road_class).upper(), osm_id,
            )
            road_count += 1

            if road_class in classes_with_sidewalks and sidewalk_count < MAX_SIDEWALK_SEGMENTS:
                inv = 1.0 / max(length, 0.001)
                perp_x, perp_y = -dy * inv, dx * inv
                offset = width * 0.5 + 1.0
                for side in (-1.0, 1.0):
                    if sidewalk_count >= MAX_SIDEWALK_SEGMENTS:
                        break
                    sx = mx + perp_x * offset * side
                    sy = my + perp_y * offset * side
                    make_actor(
                        actor_api, cube, sx, sy, z + 0.12,
                        length, 1.8, 0.16, yaw,
                        "SIDEWALK_" + str(road_count) + "_" + str(int(side)),
                        "SIDEWALK", osm_id,
                    )
                    sidewalk_count += 1
            if road_count >= MAX_ROAD_SEGMENTS:
                break
        if road_count >= MAX_ROAD_SEGMENTS:
            break
    spawned["road_segments"] = road_count
    spawned["sidewalk_segments"] = sidewalk_count


def create_rail(actor_api, cube, features, spawned):
    count = 0
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "rail":
            continue
        tags = props.get("tags") or {}
        # Avoid drawing underground metro alignments at surface level.
        if tags.get("tunnel") in {"yes", "true", "1"} or tags.get("location") == "underground":
            continue
        path = points_for_feature(props)
        if len(path) < 2:
            continue
        osm_id = str(props.get("osm_id", ""))
        for index in range(len(path) - 1):
            p1, p2 = path[index], path[index + 1]
            dx, dy = float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1])
            length = math.hypot(dx, dy)
            if length < 3.0:
                continue
            mx, my = (float(p1[0]) + float(p2[0])) * 0.5, (float(p1[1]) + float(p2[1])) * 0.5
            elevations = props.get("ground_elevations_m") or []
            z1 = float(elevations[index]) if index < len(elevations) and elevations[index] is not None else ground_elevation(props)
            z2 = float(elevations[index + 1]) if index + 1 < len(elevations) and elevations[index + 1] is not None else ground_elevation(props)
            yaw = math.degrees(math.atan2(dy, dx))
            z = (z1 + z2) * 0.5 + 0.25
            inv = 1.0 / max(length, 0.001)
            px, py = -dy * inv, dx * inv
            for side in (-0.7175, 0.7175):
                make_actor(
                    actor_api, cube, mx + px * side, my + py * side, z,
                    length, 0.13, 0.18, yaw,
                    "RAIL_" + str(count) + "_" + str(int(side * 100)),
                    "RAIL_PROXY", osm_id,
                )
            make_actor(
                actor_api, cube, mx, my, z - 0.18,
                length, 1.9, 0.16, yaw,
                "RAIL_BED_" + str(count), "RAIL_BED_PROXY", osm_id,
            )
            count += 1
            if count >= MAX_RAIL_SEGMENTS:
                break
        if count >= MAX_RAIL_SEGMENTS:
            break
    spawned["rail_segments"] = count


def create_green_and_water(actor_api, cube, features, spawned):
    green_count = 0
    water_count = 0
    for feature in features:
        props = feature.get("properties") or {}
        category = props.get("category")
        if category not in {"green", "water"}:
            continue
        points = points_for_feature(props)
        if len(points) < 3:
            continue
        xs = [float(p[0]) for p in points]
        ys = [float(p[1]) for p in points]
        length, width = max(xs) - min(xs), max(ys) - min(ys)
        if length < 3.0 or width < 3.0:
            continue
        x, y = (min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5
        z = ground_elevation(props) + (0.03 if category == "green" else 0.05)
        if category == "green":
            if green_count >= MAX_GREEN_AREAS:
                continue
            make_actor(
                actor_api, cube, x, y, z,
                length, width, 0.08, 0.0,
                "GREEN_" + feature_name(props, props.get("osm_id", "")),
                "GREEN_PROXY", props.get("osm_id", ""),
            )
            green_count += 1
        else:
            if water_count >= 500:
                continue
            make_actor(
                actor_api, cube, x, y, z,
                length, width, 0.06, 0.0,
                "WATER_" + feature_name(props, props.get("osm_id", "")),
                "WATER_PROXY", props.get("osm_id", ""),
            )
            water_count += 1
    spawned["green_space_proxies"] = green_count
    spawned["water_proxies"] = water_count


def create_poi(actor_api, cube, features, spawned):
    count = 0
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "poi":
            continue
        point = props.get("local_geometry")
        if not isinstance(point, list) or len(point) < 2 or not isinstance(point[0], (int, float)):
            continue
        x, y = float(point[0]), float(point[1])
        z = ground_elevation(props) + 1.25
        label = "POI_" + feature_name(props, props.get("osm_id", ""))
        make_actor(
            actor_api, cube, x, y, z,
            0.35, 0.35, 2.5, 0.0,
            label, "POI_MARKER", props.get("osm_id", ""),
        )
        count += 1
        if count >= MAX_POI:
            break
    spawned["poi_markers"] = count


def create_trees(actor_api, cube, sphere, features, spawned):
    count = 0
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") != "tree":
            continue
        point = props.get("local_geometry")
        if not isinstance(point, list) or len(point) < 2 or not isinstance(point[0], (int, float)):
            continue
        x, y = float(point[0]), float(point[1])
        z = ground_elevation(props)
        osm_id = str(props.get("osm_id", ""))
        make_actor(actor_api, cube, x, y, z + 1.1, 0.28, 0.28, 2.2, 0, "TREE_TRUNK_" + osm_id, "TREE_TRUNK_PROXY", osm_id)
        make_actor(actor_api, sphere, x, y, z + 3.0, 2.4, 2.4, 2.4, 0, "TREE_CANOPY_" + osm_id, "TREE_CANOPY_PROXY", osm_id)
        count += 1
        if count >= MAX_TREES:
            break
    spawned["tree_proxies"] = count


def main():
    root = project_root()
    package_path = project_file("RIDGE_GIS", "Data", "WorldBuild", "generated", "saburtalo_world.geojson")
    report_path = project_file("RIDGE_GIS", "Data", "QA", "ridge_saburtalo_worldbuild_report.json")
    package = read_json(package_path)
    features = package.get("features") or []
    if not features:
        raise RuntimeError("World package contains no features. Run prepare_saburtalo_world.py first.")

    map_action = ensure_target_map()
    actor_api = editor_actor_subsystem()
    cube = unreal.load_asset(CUBE_PATH)
    sphere = unreal.load_asset(SPHERE_PATH)
    if cube is None or sphere is None:
        raise RuntimeError("Could not load Unreal engine primitive meshes.")

    removed = clear_previous_import(actor_api)
    spawned = {}
    create_buildings(actor_api, cube, features, spawned)
    create_roads(actor_api, cube, features, spawned)
    create_rail(actor_api, cube, features, spawned)
    create_green_and_water(actor_api, cube, features, spawned)
    create_poi(actor_api, cube, features, spawned)
    create_trees(actor_api, cube, sphere, features, spawned)

    saved = unreal.EditorLoadingAndSavingUtils.save_current_level()
    if not saved:
        raise RuntimeError("Actors were generated but the map could not be saved.")

    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    report = {
        "schema": "ridge.saburtalo.unreal-import-report.v1",
        "status": "GREYBOX_IMPORTED",
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "map": MAP_PATH,
        "map_action": map_action,
        "world_partition": True,
        "removed_previous_import_actors": removed,
        "input_feature_count": len(features),
        "spawned": spawned,
        "limitations": [
            "Primitive-mesh greybox only; replace proxies with authored meshes/materials.",
            "Green and water shapes use bounding-box proxies in this first pass.",
            "Building footprints are represented by oriented rectangular massing proxies.",
            "DEM ground elevations are used only when the GIS package was prepared with --dem.",
            "No Landscape, NavMesh, traffic system, interiors, lighting bake or multiplayer runtime test is performed here."
        ],
    }
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)

    unreal.log("RIDGE Saburtalo import finished: " + json.dumps(spawned, ensure_ascii=False))
    unreal.log("QA report: " + report_path)


main()
