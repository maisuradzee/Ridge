#!/usr/bin/env python3
"""Static readiness checks for RIDGE Saburtalo GIS and procedural mesh importer.

This validates source wiring only; it does not run Unreal Build Tool, UHT, the
Editor, Landscape import, physics, navigation, PIE, or a Dedicated Server.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def validate_worldbuild(root: Path) -> dict[str, Any]:
    root = root.resolve()
    checks: list[dict[str, Any]] = []
    review_items: list[dict[str, str]] = []

    def add(check_id: str, passed: bool, detail: str) -> None:
        checks.append({
            "id": check_id,
            "status": "PASS" if passed else "FAIL",
            "detail": detail,
        })

    def read(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return ""

    manifest_path = root / "Tools/WorldBuild/saburtalo_world_manifest.json"
    project_path = root / "RIDGE.uproject"
    build_path = root / "Source/RIDGE/RIDGE.Build.cs"
    header_path = root / "Source/RIDGE/Public/RidgeWorldMeshActor.h"
    cpp_path = root / "Source/RIDGE/Private/RidgeWorldMeshActor.cpp"
    importer_path = root / "Content/Python/ridge_import_saburtalo.py"
    helper_path = root / "Tools/WorldBuild/mesh_geometry.py"
    prepare_path = root / "Tools/WorldBuild/prepare_saburtalo_world.py"
    terrain_path = root / "Tools/WorldBuild/build_saburtalo_heightmap.py"
    terrain_preflight_path = root / "Tools/WorldBuild/validate_saburtalo_terrain.py"
    dem_download_path = root / "Tools/WorldBuild/download_saburtalo_dem.py"
    package_validator_path = root / "Tools/WorldBuild/validate_world_package.py"

    manifest: dict[str, Any] = {}
    try:
        manifest = json.loads(read(manifest_path))
        add("manifest_json_valid", True, "Saburtalo world manifest parses")
    except (json.JSONDecodeError, OSError) as exc:
        add("manifest_json_valid", False, str(exc))

    try:
        project = json.loads(read(project_path))
        add("uproject_json_valid", True, "RIDGE.uproject parses")
    except (json.JSONDecodeError, OSError) as exc:
        project = {}
        add("uproject_json_valid", False, str(exc))

    enabled_plugins = {
        item.get("Name"): item.get("Enabled")
        for item in project.get("Plugins", [])
        if isinstance(item, dict)
    }
    add("engine_58", project.get("EngineAssociation") == "5.8", "Unreal Engine 5.8 project")
    add("python_editor_plugin", enabled_plugins.get("PythonScriptPlugin") is True,
        "PythonScriptPlugin enabled for editor authoring")

    editor_scripting_plugin = next(
        (item for item in project.get("Plugins", [])
         if isinstance(item, dict) and item.get("Name") == "EditorScriptingUtilities"),
        {},
    )
    editor_scripting_targets = editor_scripting_plugin.get("TargetAllowList") or []
    add("editor_scripting_utilities_editor_plugin",
        editor_scripting_plugin.get("Enabled") is True and
        "Editor" in editor_scripting_targets and
        "Game" not in editor_scripting_targets and "Server" not in editor_scripting_targets,
        "EditorScriptingUtilities is enabled only for Editor command-line Python import")
    add("procedural_mesh_plugin", enabled_plugins.get("ProceduralMeshComponent") is True,
        "ProceduralMeshComponent enabled")

    hlod_plugin = next(
        (item for item in project.get("Plugins", [])
         if isinstance(item, dict) and item.get("Name") == "WorldPartitionHLODUtilities"),
        {},
    )
    hlod_targets = hlod_plugin.get("TargetAllowList") or hlod_plugin.get("Whitelist") or []
    add("world_partition_hlod_editor_plugin",
        hlod_plugin.get("Enabled") is True and
        "Editor" in hlod_targets and
        "Game" not in hlod_targets and "Server" not in hlod_targets,
        "WorldPartitionHLODUtilities is enabled only for Editor targets")
    add("world_partition_hlod_plugin",
        enabled_plugins.get("WorldPartitionHLODUtilities") is True and
        any(
            item.get("Name") == "WorldPartitionHLODUtilities" and
            item.get("TargetAllowList") == ["Editor"]
            for item in project.get("Plugins", [])
            if isinstance(item, dict)
        ),
        "WorldPartitionHLODUtilities is enabled for the Editor target only")
    add("procedural_mesh_build_dependency", '"ProceduralMeshComponent"' in read(build_path),
        "RIDGE module links ProceduralMeshComponent")

    coordinate = manifest.get("coordinate_system", {})
    add("projected_metric_crs", coordinate.get("projected_crs") == "EPSG:32638",
        "World geometry uses projected metric CRS EPSG:32638")
    add("axis_convention", coordinate.get("engine_axes") == "X=east, Y=north, Z=up",
        "GIS and Unreal axis convention is explicit")
    add("world_partition_enabled", manifest.get("world_partition", {}).get("enabled") is True,
        "World Partition is declared in the manifest")

    header = read(header_path)
    cpp = read(cpp_path)
    add("world_mesh_actor_header_exists", bool(header), "RidgeWorldMeshActor.h")
    add("world_mesh_actor_cpp_exists", bool(cpp), "RidgeWorldMeshActor.cpp")
    add("world_mesh_actor_uclass", "UCLASS()" in header and "ARidgeWorldMeshActor" in header,
        "Procedural mesh actor is reflected to Unreal")
    add("world_mesh_actor_blueprint_api", "BuildWorldMesh" in header and "SetWorldMaterial" in header,
        "Mesh build and material APIs are exposed")
    add("world_mesh_component", "UProceduralMeshComponent" in header and
        "CreateMeshSection" in cpp, "Actor owns a ProceduralMeshComponent")
    add("mesh_input_validation", "Vertices.Num() < 3" in cpp and
        "Triangles.Num() % 3" in cpp and "Vertices.IsValidIndex(Index)" in cpp,
        "Mesh input and triangle indices are validated")
    add("mesh_navigation_collision",
        "SetCanEverAffectNavigation(bCreateCollision && bAffectNavigation)" in cpp and
        "SetCollisionEnabled" in cpp and
        "SetCanEverAffectNavigation(false)" in cpp and
        "bool bAffectNavigation" in header,
        "Collision and NavMesh participation are explicit independent mesh settings")

    importer = read(importer_path)
    helper = read(helper_path)
    prepare = read(prepare_path)
    terrain = read(terrain_path)
    terrain_preflight = read(terrain_preflight_path)
    dem_download = read(dem_download_path)
    package_validator = read(package_validator_path)
    add("mesh_geometry_helper_exists", bool(helper), "Standalone tested polygon and road mesh helpers")
    add("polygon_ear_clipping", "def triangulate_ring" in helper and "ear" in helper.lower(),
        "Concave polygon triangulation is implemented")
    add("building_polygon_extrusion", "def extruded_building_mesh" in helper,
        "Buildings use real polygon footprints and vertical walls")
    add("terrain_draped_roads", "def road_strip_mesh" in helper and
        "surface_elevations_m" in prepare and "--dem" in prepare,
        "Roads follow per-vertex terrain elevations")
    add("dsm_aware_building_base", "def assign_building_base_elevations" in prepare and
        "nearby_road_surface_idw_estimate" in prepare and
        "declared_dtm_building_footprint_median" in prepare,
        "Buildings distinguish rooftop-prone DSM samples from DTM base elevations")
    add("mapped_building_entrances", "def attach_entrance_nodes" in prepare and
        "entrances_local_m" in prepare and 'node["entrance"]' in prepare,
        "OSM entrance nodes are linked to the nearest building footprint")
    add("building_interior_floors_and_stairs", "def add_building_interiors" in importer and
        "building_floors" in importer and "building_stairs" in importer and
        "staircase_mesh" in importer and "doorway_edges=doorways" in importer,
        "Building shells include door openings, per-floor plates and stair cores where footprints permit")
    add("interior_stairs_fit_footprints", "oriented_rectangle_fits" in importer and
        "polygon_anchor" in importer and "stair_core_outside_footprint" in importer and
        "add_mesh(" in importer and 'tile_origin=origin' in importer,
        "Stair flights/landings must fit inside concave footprints and floorplates remain tile-aligned")
    add("interior_floor_budget_gate", "MAX_BUILDING_FLOORS" in importer and
        "buildings_missing_floorplates" in importer and
        "generated_floorplates != floors" in importer,
        "Floorplate caps are reported and stair geometry is withheld if floors are incomplete")
    add("tile_chunking", "TILE_SIZE_M = 256.0" in importer and
        "def new_bucket" in importer and "spawn_mesh_chunks" in importer,
        "Procedural geometry is merged into 256 m World Partition chunks")
    add("runtime_mesh_actor_used", "/Script/RIDGE.RidgeWorldMeshActor" in importer and
        "build_world_mesh(" in importer,
        "Editor importer creates procedural runtime mesh actors")

    add("strict_tile_geometry_partition",
        "def partition_buckets_to_world_tiles" in importer and
        "split_triangle_mesh_by_tiles" in importer and
        "all_meshes_clipped_to_tile_bounds" in importer and
        "geometry outside its World Partition tile bounds" in importer,
        "All generated triangles are clipped into their real 256 m cells and checked before actor spawn")

    add("world_clip_bounds_pipeline",
        "def clip_triangle_mesh_to_bounds" in helper and
        "clip_triangle_mesh_to_bounds" in importer and
        "world_clip_bounds_local_m" in importer and
        "world_clip_outside_vertex_count" in importer and
        "Generated geometry contains vertices outside the buffered world clip bounds" in importer and
        "world_clip_bounds_local_m" in prepare and
        "world_clip_buffer_m" in prepare and
        isinstance(manifest.get("world_clip"), dict) and
        manifest.get("world_clip", {}).get("buffer_m") == 512.0,
        "Generated mesh triangles are clipped to the projected AOI plus a documented 512 m context buffer before tile splitting")

    add("mesh_actor_batch_budgets",
        "def split_mesh_into_batches" in helper and
        "MAX_VERTICES_PER_MESH_ACTOR" in importer and
        "MAX_TRIANGLES_PER_MESH_ACTOR" in importer and
        "mesh_batch_limits" in importer,
        "Large tile/surface meshes are divided into bounded self-contained procedural actors")

    add("collision_navigation_policy",
        "bool bAffectNavigation" in read(root / "Source/RIDGE/Public/RidgeWorldMeshActor.h") and
        "bCreateCollision && bAffectNavigation" in read(root / "Source/RIDGE/Private/RidgeWorldMeshActor.cpp") and
        "navigation_surfaces" in importer and
        "affects_navigation" in importer,
        "Physics collision and NavMesh participation are controlled independently by surface type")

    hlod_script = read(root / "Tools/WorldBuild/Build-SaburtaloHLODs.ps1")
    add("world_partition_hlod_sources",
        "def ensure_hlod_layer" in importer and
        "HLODLayerFactory" in importer and
        "HLODLayerType.MESH_SIMPLIFY" in importer and
        "enable_auto_lod_generation" in importer and
        "hlod_batching_policy" in importer and
        "hlod_source_actor_count" in importer,
        "Eligible static world surfaces are assigned to a simplified-mesh HLOD Layer")

    add("world_partition_hlod_commandlet",
        bool(hlod_script) and
        "-run=WorldPartitionBuilderCommandlet" in hlod_script and
        "-Builder=WorldPartitionHLODsBuilder" in hlod_script and
        "-SetupHLODs" in hlod_script and
        "-BuildHLODs" in hlod_script and
        "HLOD_Saburtalo_Simplified.uasset" in hlod_script,
        "A guarded UE 5.8 commandlet runner sets up and builds the configured World Partition HLODs")

    add("world_partition_hlod_runner_preflight",
        "Build.version" in hlod_script and
        "MajorVersion" in hlod_script and "MinorVersion" in hlod_script and
        "5.8" in hlod_script and
        "SB_Blockout_01.umap" in hlod_script and
        "-AllowCommandletRendering" in hlod_script and
        "LASTEXITCODE" in hlod_script,
        "HLOD runner verifies UE 5.8, saved map, layer asset, commandlet rendering and process exit code")

    if "UProceduralMeshComponent" in header and "UStaticMeshComponent" not in header:
        review_items.append({
            "id": "hlod_procedural_mesh_compatibility",
            "status": "REVIEW_REQUIRED",
            "detail": "World chunks are currently UProceduralMeshComponent sources. The stock Mesh Simplify HLOD source requirement and actual proxy output must be verified in UE 5.8; a persistent static-mesh bake or custom HLOD builder may be required.",
        })

    if "Landscape heightmap import is a separate editor step" in importer:
        review_items.append({
            "id": "landscape_editor_import",
            "status": "NOT_RUN",
            "detail": "The pipeline prepares and validates the 16-bit heightmap but does not create a Landscape actor. Import it in UE 5.8 Editor and verify orientation, transform and saved map.",
        })

    review_items.append({
        "id": "landscape_component_layout_performance",
        "status": "REVIEW_REQUIRED",
        "detail": "Benchmark the 2017x2017 16x16-components/2x2-sections layout against the 32x32-components/1x1-section alternative with the current 256 m World Partition setup.",
    })
    stage_index = importer.find("staged_save = unreal.EditorLoadingAndSavingUtils.save_current_level()")
    cleanup_index = importer.find("clear_previous_import(actor_api, build_id)")
    final_save_index = importer.find("saved = unreal.EditorLoadingAndSavingUtils.save_current_level()", cleanup_index)
    add("transactional_world_reimport",
        "RIDGE_BUILD_ID:" in importer and
        stage_index >= 0 and cleanup_index > stage_index and final_save_index > cleanup_index and
        "The previous imported world was preserved" in importer,
        "Previous world actors are retained until a complete new generation is staged to disk")
    add("player_start_fallback_preserved", "def preserve_previous_generated_start" in importer and
        "previous_generated_start_preserved_no_road_candidate" in importer and
        "previous_generated_start_preserved_spawn_failed" in importer,
        "A missing road candidate or PlayerStart spawn failure cannot delete the last committed start")

    add("materials_authored", "def ensure_materials" in importer and
        "MaterialEditingLibrary.recompile_material" in importer,
        "Surface materials are authored and compiled in the Editor")
    add("building_facade_detail", "def add_facade_details" in importer and
        "building_windows" in importer and "balconies" in importer,
        "Building shells receive windows and balcony detailing")
    add("waterway_mesh_import", '"green", "water", "waterway"' in importer and
        'counters["waterway_segments"]' in importer and "road_strip_mesh" in importer,
        "Rivers and streams are imported as terrain-following water surfaces")
    add("bridge_geometry_import", '"bridges": (' in importer and
        'def add_vertical_barrier' in importer and
        'counters["bridge_piers"]' in importer and 'road_tunnels_not_drawn_at_surface' in importer,
        "Bridge decks, railings, supports and below-ground tunnel suppression are wired")
    add("bus_shelter_street_furniture", "def add_bus_shelter" in importer and
        "bus_shelters" in importer and '"bus_shelter":' in importer,
        "Bus stops can receive canopy, glazing, posts and bench street furniture")
    add("broadleaf_tree_mesh", "def add_ellipsoid" in importer and
        'add_ellipsoid(buckets, "trees"' in importer,
        "Mapped tree positions receive rounded volumetric canopy proxies")
    add("street_lights_spaced", "next_lamp_m += 40.0" in importer and
        "lamp_offset = width * 0.5" in importer,
        "Street furniture is spaced along road distance and offset from the roadway")
    add("terrain_heightmap_tool", bool(terrain) and "heightmap" in terrain.lower(),
        "Copernicus DEM Landscape heightmap tool exists")
    add("osm_api_bbox_fallback",
        "def fetch_osm_api_map" in prepare and
        "https://api.openstreetmap.org/api/0.6/map?" in prepare and
        "fetch_overpass(query, bbox)" in prepare and
        "osm_api_incomplete_ways" in prepare,
        "Official OSM API bbox fallback reconstructs way geometry when public Overpass mirrors are unavailable")
    add("copernicus_dem_downloader",
        bool(dem_download) and
        "copernicus-dem-30m" in dem_download and
        "copernicus-dem-90m" in dem_download and
        "validate_raster_coverage" in dem_download and
        "sha256_file" in dem_download and
        "EGM2008" in dem_download,
        "Copernicus GLO-30/GLO-90 downloader verifies raster CRS, AOI coverage, elevation probes and records SHA-256/source resolution")
    add("terrain_import_preflight_tool",
        bool(terrain_preflight) and
        "def validate_terrain_contract" in terrain_preflight and
        "heightmap_16bit_grayscale" in terrain_preflight and
        "sha256_file" in terrain_preflight and
        "actual_dem_sha256" in terrain_preflight and
        "elevation_raster_sha256_valid" in terrain_preflight and
        "elevation_source_sha256_consistent" in terrain_preflight and
        "heightmap_xy_z_transform" in terrain_preflight,
        "Terrain preflight verifies 16-bit heightmap format, Landscape transforms and same-raster SHA-256 provenance")
    add("landscape_grid_vertex_alignment",
        "def landscape_grid_parameters" in terrain and
        "expand_projected_bounds" in terrain and
        "world_clip" in terrain and
        "from_origin" in terrain and
        "raster_pixel_centres_match_landscape_vertices" in terrain,
        "DEM pixel centres align with the N-vertex/N-1-interval Unreal Landscape grid")
    add("landscape_local_xy_placement",
        "landscape_vertex_bounds_local_m" in terrain and
        "landscape_corner_coordinates_local_cm" in terrain and
        "world_origin_longitude" in terrain,
        "Heightmap report exposes Landscape XY extent relative to the GIS world origin")
    add("world_package_validator_exists", bool(package_validator) and
        "def validate_world_package" in package_validator,
        "Generated GeoJSON packages have a dedicated pre-import validator")
    add("world_package_contracts", all(token in package_validator for token in (
        "osm_id", "triangulate_ring", "surface_elevations_m", "ODbL-1.0", "area_of_interest", "world_clip_bounds_local_m", "world_clip_buffer_m"
    )),
        "Package validation checks OSM identity, polygon topology, elevation alignment, attribution and AOI")
    validation_index = importer.find("package_validation = validate_world_package(package, manifest)")
    map_mutation_index = importer.find("map_action = ensure_target_map()")
    add("importer_package_validation_gate",
        "from validate_world_package import validate_world_package" in importer and
        validation_index >= 0 and map_mutation_index > validation_index and
        'GeoJSON package validation failed before any map mutation' in importer,
        "Unreal import refuses invalid GIS packages before creating or modifying the target map")
    add("osm_attribution", "OpenStreetMap" in prepare and "ODbL-1.0" in prepare,
        "OSM source attribution and license metadata are retained")

    failed = sum(item["status"] == "FAIL" for item in checks)
    return {
        "schema": "ridge.saburtalo.worldbuild-static-validation.v1",
        "status": "STATIC_PASS" if failed == 0 else "FAIL",
        "checks": len(checks),
        "passed": len(checks) - failed,
        "failed": failed,
        "ue_build_status": "NOT_RUN_STATIC_ONLY",
        "ue_editor_import_status": "NOT_RUN_STATIC_ONLY",
        "runtime_status": "NOT_RUN_STATIC_ONLY",
        "review_required": len(review_items),
        "review_items": review_items,
        "checks_detail": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--report-path", type=Path, default=None)
    args = parser.parse_args()
    report = validate_worldbuild(args.project_root)
    output = args.report_path or (
        args.project_root / "RIDGE_GIS/Data/QA/ridge_saburtalo_worldbuild_static_validation.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "checks": report["checks"],
        "passed": report["passed"],
        "failed": report["failed"],
        "failed_checks": [
            item["id"] for item in report["checks_detail"] if item["status"] == "FAIL"
        ],
        "ue_build_status": report["ue_build_status"],
        "ue_editor_import_status": report["ue_editor_import_status"],
        "review_required": report["review_required"],
        "review_items": [item["id"] for item in report["review_items"]],
        "report": str(output),
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "STATIC_PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
